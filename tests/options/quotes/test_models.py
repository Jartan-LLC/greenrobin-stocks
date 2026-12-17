"""``OptionQuote`` read from the captured market-data entry, and the ``QuotedOption`` result."""

import dataclasses
import datetime
from collections.abc import Callable
from decimal import Decimal

import pytest

from greenrobin_stocks import OptionInstrument, OptionQuote, QuotedOption, UnreadableFieldError
from greenrobin_stocks._models.base import build
from tests.client.exceptions_support import ROUND_TRIPS
from tests.declared_keys import assert_kept_in_raw
from tests.options.quotes.fixtures import OPTION_ID, OPTION_URL, committed_entry, committed_option

pytestmark = pytest.mark.unit

TEXT = ("instrument", "symbol", "occ_symbol", "state", "pricing_model")
NUMBERS = (
    "adjusted_mark_price",
    "adjusted_mark_price_round_down",
    "ask_price",
    "bid_price",
    "break_even_price",
    "high_price",
    "low_price",
    "last_trade_price",
    "mark_price",
    "previous_close_price",
    "delta",
    "gamma",
    "rho",
    "theta",
    "vega",
    "implied_volatility",
    "chance_of_profit_long",
    "chance_of_profit_short",
)
COUNTS = ("ask_size", "bid_size", "last_trade_size", "open_interest", "volume")


# The fields and their kinds


def test_each_field_reads_with_its_kind():
    payload = committed_entry()

    quote = build(OptionQuote, payload)

    assert quote.raw is payload
    assert (quote.instrument_id, quote.instrument) == (OPTION_ID, OPTION_URL)
    for name in TEXT:
        assert getattr(quote, name) == payload[name]
    assert quote.previous_close_date == datetime.date.fromisoformat(payload["previous_close_date"])
    assert isinstance(quote.updated_at, datetime.datetime)
    assert quote.updated_at.tzinfo is not None
    for name in NUMBERS:
        assert getattr(quote, name) == Decimal(payload[name])
        assert isinstance(getattr(quote, name), Decimal)
    for name in COUNTS:
        value = getattr(quote, name)
        assert type(value) is int
        assert value == int(payload[name])


def test_an_undeclared_key_is_reachable_through_raw_only():
    payload = committed_entry()
    payload["synthetic_extra"] = "kept"

    quote = build(OptionQuote, payload)

    assert quote.raw["synthetic_extra"] == "kept"
    with pytest.raises(AttributeError):
        _ = quote.synthetic_extra  # type: ignore[attr-defined]


def test_the_fill_rates_stay_in_raw_named_in_the_docstring():
    sent: dict[str, object] = {
        "high_fill_rate_buy_price": None,
        "high_fill_rate_sell_price": None,
        "low_fill_rate_buy_price": None,
        "low_fill_rate_sell_price": None,
    }

    quote = build(OptionQuote, {**committed_entry(), **sent})

    assert_kept_in_raw(OptionQuote, quote, sent)


@pytest.mark.parametrize("absent", ["removed", None, ""], ids=["removed", "null", "empty"])
@pytest.mark.parametrize("name", ["ask_price", "volume", "updated_at", "state"])
def test_an_absent_value_reads_none(name: str, absent: object):
    payload = committed_entry()
    if absent == "removed":
        del payload[name]
    else:
        payload[name] = absent

    assert getattr(build(OptionQuote, payload), name) is None


def test_an_unreadable_price_fails_naming_the_field():
    payload = committed_entry()
    payload["ask_price"] = "x"

    with pytest.raises(UnreadableFieldError, match=r"OptionQuote\.ask_price"):
        build(OptionQuote, payload)


# QuotedOption


def quoted() -> tuple[QuotedOption, dict[str, object], dict[str, object]]:
    option_payload = committed_option()
    entry_payload = committed_entry()
    result = QuotedOption(
        build(OptionInstrument, option_payload), build(OptionQuote, entry_payload)
    )
    return result, option_payload, entry_payload


def test_raw_keeps_each_payload_under_its_own_key():
    option_payload = committed_option()
    entry_payload = committed_entry()
    # A field both payloads carry, with a value each, made up.
    option_payload["state"] = "synthetic-option-state"
    entry_payload["state"] = "synthetic-quote-state"

    result = QuotedOption(
        build(OptionInstrument, option_payload), build(OptionQuote, entry_payload)
    )

    assert set(result.raw) == {"option", "quote"}
    assert result.raw["option"] is option_payload
    assert result.raw["quote"] is entry_payload
    assert result.raw["option"]["state"] == "synthetic-option-state"
    assert result.raw["quote"]["state"] == "synthetic-quote-state"


def test_raw_agrees_with_the_attributes_raw():
    result, _, _ = quoted()

    assert result.quote is not None
    assert result.raw["option"] is result.option.raw
    assert result.raw["quote"] is result.quote.raw


def test_raw_without_a_quote_holds_none_under_quote():
    option_payload = committed_option()

    result = QuotedOption(build(OptionInstrument, option_payload), None)

    assert result.quote is None
    assert dict(result.raw) == {"option": option_payload, "quote": None}


def test_raw_is_read_only():
    result, _, _ = quoted()

    with pytest.raises(TypeError):
        result.raw["quote"] = None  # type: ignore[index]
    with pytest.raises(TypeError):
        del result.raw["option"]  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        result.raw = {}  # type: ignore[misc]
    assert set(result.raw) == {"option", "quote"}


def without_quote() -> QuotedOption:
    return QuotedOption(build(OptionInstrument, committed_option()), None)


# Models compare by identity, so a copy is checked by its parts and its ``.raw``, not by ``==``.


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_a_result_with_a_quote_survives_a_pickle_and_copies(
    round_trip: Callable[[QuotedOption], QuotedOption],
):
    result, option_payload, entry_payload = quoted()

    copied = round_trip(result)

    assert type(copied) is QuotedOption
    assert copied.quote is not None
    assert copied.option.raw == option_payload
    assert copied.quote.raw == entry_payload
    assert dict(copied.raw) == dict(result.raw)
    assert copied.raw["option"] is copied.option.raw
    assert copied.raw["quote"] is copied.quote.raw
    with pytest.raises(TypeError):
        copied.raw["quote"] = None  # type: ignore[index]


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_a_result_without_a_quote_survives_a_pickle_and_copies(
    round_trip: Callable[[QuotedOption], QuotedOption],
):
    result = without_quote()

    copied = round_trip(result)

    assert type(copied) is QuotedOption
    assert copied.quote is None
    assert dict(copied.raw) == {"option": committed_option(), "quote": None}
    assert copied.raw["option"] is copied.option.raw
    with pytest.raises(TypeError):
        copied.raw["option"] = {}  # type: ignore[index]


@pytest.mark.parametrize("name", ["option", "quote"])
def test_the_attributes_cannot_be_assigned(name: str):
    result, _, _ = quoted()

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(result, name, None)


def test_quoted_option_has_no_public_method():
    result, _, _ = quoted()
    public = [name for name in dir(result) if not name.startswith("_")]

    assert sorted(public) == ["option", "quote", "raw"]
    assert not any(callable(getattr(result, name)) for name in public)
    assert isinstance(vars(QuotedOption)["raw"], property)
