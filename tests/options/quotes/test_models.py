"""``OptionQuote`` read from the captured market-data entry, and the ``QuotedOption`` result."""

import dataclasses
import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import OptionInstrument, OptionQuote, QuotedOption, UnreadableFieldError
from greenrobin_stocks._models.base import build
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


def test_raw_is_the_option_record_updated_with_its_market_data():
    result, option_payload, entry_payload = quoted()

    assert result.option.raw is option_payload
    assert result.quote is not None
    assert result.quote.raw is entry_payload
    assert dict(result.raw) == {**option_payload, **entry_payload}
    assert result.raw["state"] == entry_payload["state"]
    assert result.raw["chain_id"] == option_payload["chain_id"]
    assert result.raw["ask_price"] == entry_payload["ask_price"]


def test_raw_without_a_quote_is_the_option_record():
    option_payload = committed_option()

    result = QuotedOption(build(OptionInstrument, option_payload), None)

    assert result.quote is None
    assert dict(result.raw) == option_payload


def test_raw_is_read_only_and_kept_from_the_payloads_it_was_built_from():
    result, option_payload, _ = quoted()

    with pytest.raises(TypeError):
        result.raw["ask_price"] = "1.00"  # type: ignore[index]
    with pytest.raises(AttributeError):
        result.raw = {}  # type: ignore[misc]
    option_payload["chain_id"] = "changed later"
    assert result.raw["chain_id"] != "changed later"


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
