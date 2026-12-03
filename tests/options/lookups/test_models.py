"""The option models, built from the copied fixtures."""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    OptionChain,
    OptionChainUnderlying,
    OptionInstrument,
    OptionTickSchedule,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import build
from tests.declared_keys import assert_last_declared_fields
from tests.options.lookups.fixtures import (
    AAPL_ID,
    CHAIN_ID,
    INSTRUMENTS,
    OPTION_ID,
    OPTION_URL,
    UNDERLYING_ID,
    chain,
    option,
)

pytestmark = pytest.mark.unit

UTC = datetime.UTC


def test_a_chain_reads_every_declared_field():
    payload = chain()

    model = build(OptionChain, payload)

    assert model.raw is payload
    assert model.id == CHAIN_ID
    assert model.symbol == "AAPL"
    assert model.can_open_position is True
    assert model.expiration_dates == [datetime.date(2026, 1, 2)]
    assert model.trade_value_multiplier == Decimal("122.5555")
    assert type(model.trade_value_multiplier) is Decimal
    assert model.extended_hours_state == "enabled"
    assert model.late_close_state == "disabled"
    assert model.settle_on_open is False
    underlying = model.underlying_instruments
    assert underlying is not None
    assert [type(u) for u in underlying] == [OptionChainUnderlying]
    assert (underlying[0].id, underlying[0].instrument) == (
        UNDERLYING_ID,
        f"{INSTRUMENTS}{AAPL_ID}/",
    )
    assert underlying[0].quantity == 1
    assert type(underlying[0].quantity) is int
    ticks = model.min_ticks
    assert isinstance(ticks, OptionTickSchedule)
    assert (ticks.above_tick, ticks.below_tick, ticks.cutoff_price) == (
        Decimal("0.05"),
        Decimal("0.05"),
        Decimal("1.55"),
    )
    multileg = model.min_ticks_multileg
    assert isinstance(multileg, OptionTickSchedule)
    assert str(multileg.cutoff_price) == "0.00"


def test_an_undeclared_chain_field_is_reachable_through_raw_only():
    model = build(OptionChain, chain())

    assert "cash_component" in model.raw
    with pytest.raises(AttributeError):
        model.cash_component  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # noqa: B018


def test_an_option_reads_every_declared_field():
    payload = option()
    payload["synthetic_undeclared"] = "synthetic"

    model = build(OptionInstrument, payload)

    assert model.raw is payload
    assert (model.id, model.chain_id, model.url) == (OPTION_ID, CHAIN_ID, OPTION_URL)
    assert (model.chain_symbol, model.type, model.state) == ("AAPL", "call", "active")
    assert (model.tradability, model.rhs_tradability) == ("tradable", "tradable")
    assert model.underlying_type == "equity"
    assert model.expiration_date == datetime.date(2026, 1, 2)
    assert model.issue_date == datetime.date(2026, 1, 2)
    assert model.strike_price == Decimal("122.5555")
    assert str(model.strike_price) == "122.5555"
    assert model.trade_value_multiplier == Decimal("122.5555")
    assert isinstance(model.min_ticks, OptionTickSchedule)
    assert model.min_ticks.above_tick == Decimal("0.05")
    assert model.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert model.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert model.sellout_datetime == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    expires = model.expiration_datetime
    assert expires is not None
    assert expires.utcoffset() == datetime.timedelta(hours=-5)
    assert model.raw["synthetic_undeclared"] == "synthetic"
    assert not hasattr(model, "synthetic_undeclared")


# Each key the option declares from the live reads: the value sent, and the value read.
OPTION_KEYS: dict[str, tuple[object, object]] = {
    "formatted_strike_price": ("$122.56", "$122.56"),
    "long_strategy_code": ("synthetic_long_code", "synthetic_long_code"),
    "original_expiration_date": ("2026-01-02", datetime.date(2026, 1, 2)),
    "short_strategy_code": ("synthetic_short_code", "synthetic_short_code"),
}


def test_an_option_reads_each_key_seen_set_live_with_its_kind():
    payload = option()
    payload.update({name: value for name, (value, _) in OPTION_KEYS.items()})

    model = build(OptionInstrument, payload)

    for name, (_, expected) in OPTION_KEYS.items():
        value = getattr(model, name)
        assert (value, type(value)) == (expected, type(expected)), name


def test_the_keys_seen_set_live_are_the_options_last_declared_fields():
    assert_last_declared_fields(OptionInstrument, OPTION_KEYS)


@pytest.mark.parametrize("empty", [None, "", ...], ids=["null", "empty", "absent"])
def test_an_options_key_seen_set_live_reads_none_when_absent_null_or_empty(empty: object):
    payload = option()
    for name in OPTION_KEYS:
        del payload[name]
        if empty is not ...:
            payload[name] = empty

    model = build(OptionInstrument, payload)

    for name in OPTION_KEYS:
        assert getattr(model, name) is None, name


@pytest.mark.parametrize(
    "value",
    ["2026-01-02", ["2026-13-01"], [5], ["2026-01-02 "]],
    ids=["not-a-list", "no-such-month", "not-a-str", "space"],
)
def test_unreadable_expiration_dates_raise_naming_the_field(value: Any):
    payload = chain()
    payload["expiration_dates"] = value

    with pytest.raises(UnreadableFieldError, match=r"^OptionChain\.expiration_dates: "):
        build(OptionChain, payload)


@pytest.mark.parametrize("value", [None, "", []], ids=["null", "empty-string", "empty-list"])
def test_absent_or_empty_expiration_dates(value: Any):
    payload = chain()
    payload["expiration_dates"] = value

    expected: list[datetime.date] | None = [] if value == [] else None
    assert build(OptionChain, payload).expiration_dates == expected
