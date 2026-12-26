"""The stage-1 builders, ``OrderSpec`` and the refusal order."""

import dataclasses
import re
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import checks
from greenrobin_stocks._stock_orders._placement.checks import (
    SESSIONS,
    SIDES,
    TIMES_IN_FORCE,
    TRAIL_TYPES,
    DollarSpec,
    LimitSpec,
    MarketSpec,
    OrderKind,
    OrderSpec,
    Session,
    Side,
    StopLimitSpec,
    StopLossSpec,
    TimeInForce,
    TrailingSpec,
    TrailType,
    caller_prices,
    dollar_order,
    quantity_order,
    trailing_order,
)

pytestmark = pytest.mark.unit

# The stage-1 names the sub-package binds, the ones the tax-lot sell imports.
STAGE_1_NAMES = [
    "Asked",
    "Numbers",
    "MarketSpec",
    "LimitSpec",
    "check_order",
    "check_positive",
]


class Timing(typing.TypedDict):
    """The keyword arguments every builder takes, so unpacking them reaches no other."""

    time_in_force: object
    market_hours: object


REGULAR: Timing = {"time_in_force": "gtc", "market_hours": "regular_hours"}


class Common(typing.TypedDict):
    """The fields every share-quantity spec type holds."""

    symbol: str
    side: Side
    quantity: Decimal
    time_in_force: TimeInForce
    market_hours: Session


# Vocabulary and OrderSpec


@pytest.mark.parametrize("name", STAGE_1_NAMES)
def test_each_stage_1_contract_name_imports_from_the_sub_package(name: str) -> None:
    assert getattr(_placement, name) is getattr(checks, name)


def test_the_sub_package_still_exports_nothing() -> None:
    assert _placement.__all__ == []
    assert _placement.CLIENT_DOC == ""


@pytest.mark.parametrize(
    ("alias", "values", "accepted"),
    [
        (Side, ("buy", "sell"), SIDES),
        (TimeInForce, ("gtc", "gfd"), TIMES_IN_FORCE),
        (Session, ("regular_hours", "extended_hours", "all_day_hours"), SESSIONS),
        (TrailType, ("amount", "percentage"), TRAIL_TYPES),
    ],
)
def test_each_choice_alias_and_tuple_hold_the_same_values_in_order(
    alias: object, values: tuple[str, ...], accepted: tuple[str, ...]
) -> None:
    assert typing.get_args(alias) == values
    assert accepted == values


def test_the_order_kinds() -> None:
    assert typing.get_args(OrderKind) == (
        "market",
        "limit",
        "stop_loss",
        "stop_limit",
        "trailing_stop",
    )


@pytest.mark.parametrize(
    ("spec_type", "kind", "own_fields"),
    [
        (MarketSpec, "market", ["quantity"]),
        (DollarSpec, "market", ["amount_in_dollars"]),
        (LimitSpec, "limit", ["quantity", "limit_price"]),
        (StopLossSpec, "stop_loss", ["quantity", "stop_price"]),
        (StopLimitSpec, "stop_limit", ["quantity", "limit_price", "stop_price"]),
        (TrailingSpec, "trailing_stop", ["quantity", "trail_amount", "trail_type"]),
    ],
)
def test_each_order_spec_type_has_its_kinds_fields_in_order(
    spec_type: type[OrderSpec], kind: OrderKind, own_fields: list[str]
) -> None:
    assert [field.name for field in dataclasses.fields(spec_type)] == [
        "symbol",
        "side",
        *own_fields,
        "time_in_force",
        "market_hours",
    ]
    assert spec_type.kind == kind


def test_order_spec_is_the_union_of_the_six_kind_types() -> None:
    assert typing.get_args(OrderSpec) == (
        MarketSpec,
        DollarSpec,
        LimitSpec,
        StopLossSpec,
        StopLimitSpec,
        TrailingSpec,
    )


def test_an_order_spec_is_frozen() -> None:
    spec = quantity_order("ABCD", "1", "buy", time_in_force="gfd", market_hours="regular_hours")
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.quantity = Decimal(2)  # pyright: ignore[reportAttributeAccessIssue] -- OrderSpec is frozen


def test_a_direct_order_spec_runs_no_check_and_equals_the_builders() -> None:
    unchecked = LimitSpec(
        symbol=" abcd ",
        side="sell",
        quantity=Decimal("-1.123456789"),
        limit_price=Decimal("0.37733"),
        time_in_force="gtc",
        market_hours="all_day_hours",
    )
    assert unchecked.quantity == Decimal("-1.123456789")
    total = LimitSpec(
        symbol="ABCD",
        side="sell",
        quantity=Decimal("5.000"),
        limit_price=Decimal("0.3773"),
        time_in_force="gtc",
        market_hours="regular_hours",
    )
    built = quantity_order("abcd", "5.000", "sell", limit_price="0.3773", **REGULAR)
    assert total == built


# quantity_order


@pytest.mark.parametrize(
    ("limit_price", "stop_price", "kind"),
    [
        (None, None, "market"),
        ("0.3800", None, "limit"),
        (None, "0.4", "stop_loss"),
        ("0.3800", "0.4", "stop_limit"),
    ],
)
def test_quantity_order_derives_the_kind_from_the_prices_given(
    limit_price: str | None, stop_price: str | None, kind: OrderKind
) -> None:
    spec = quantity_order(
        " efgh",
        "10",
        "sell",
        limit_price=limit_price,
        stop_price=stop_price,
        time_in_force="gfd",
        market_hours="regular_hours",
    )
    common: Common = {
        "symbol": "EFGH",
        "side": "sell",
        "quantity": Decimal(10),
        "time_in_force": "gfd",
        "market_hours": "regular_hours",
    }
    expected = {
        "market": MarketSpec(**common),
        "limit": LimitSpec(**common, limit_price=Decimal("0.3800")),
        "stop_loss": StopLossSpec(**common, stop_price=Decimal("0.4")),
        "stop_limit": StopLimitSpec(
            **common, limit_price=Decimal("0.3800"), stop_price=Decimal("0.4")
        ),
    }
    assert spec == expected[kind]
    assert spec.kind == kind
    assert str(spec.quantity) == "10"
    assert [str(price) for price in caller_prices(spec).values()] == [
        price for price in (limit_price, stop_price) if price is not None
    ]


def test_quantity_order_keeps_the_callers_digits() -> None:
    spec = quantity_order("ABCD", "10.000", "buy", limit_price="0.38000", **REGULAR)
    assert isinstance(spec, LimitSpec)
    assert str(spec.quantity) == "10.000"
    assert str(spec.limit_price) == "0.38000"


def test_a_limit_order_trades_outside_regular_hours() -> None:
    spec = quantity_order(
        "ABCD", "3", "buy", limit_price="1.05", time_in_force="gtc", market_hours="extended_hours"
    )
    assert spec.kind == "limit"
    assert spec.market_hours == "extended_hours"


def test_a_regular_hours_fractional_market_quantity_is_accepted() -> None:
    spec = quantity_order("ABCD", "0.5", "buy", time_in_force="gfd", market_hours="regular_hours")
    assert str(spec.quantity) == "0.5"
    assert spec.kind == "market"


# dollar_order


def test_dollar_order_returns_a_market_spec_for_the_amount() -> None:
    spec = dollar_order("efgh", "1.00", "buy", time_in_force="gfd", market_hours="regular_hours")
    assert spec == DollarSpec(
        symbol="EFGH",
        side="buy",
        amount_in_dollars=Decimal("1.00"),
        time_in_force="gfd",
        market_hours="regular_hours",
    )
    assert spec.kind == "market"
    assert str(spec.amount_in_dollars) == "1.00"
    assert not hasattr(spec, "quantity")


# trailing_order


@pytest.mark.parametrize("trail_type", TRAIL_TYPES)
def test_trailing_order_returns_a_trailing_stop_spec(trail_type: TrailType) -> None:
    spec = trailing_order(
        "abcd",
        100,
        "sell",
        "0.0500",
        trail_type=trail_type,
        time_in_force="gtc",
        market_hours="regular_hours",
    )
    assert spec == TrailingSpec(
        symbol="ABCD",
        side="sell",
        quantity=Decimal(100),
        trail_amount=Decimal("0.0500"),
        trail_type=trail_type,
        time_in_force="gtc",
        market_hours="regular_hours",
    )
    assert str(spec.trail_amount) == "0.0500"


def test_a_trailing_trail_is_not_checked_against_an_increment() -> None:
    spec = trailing_order(
        "ABCD",
        "1",
        "buy",
        "12.345678",
        trail_type="amount",
        time_in_force="gtc",
        market_hours="regular_hours",
    )
    assert str(spec.trail_amount) == "12.345678"


# The refusal order


def _refusal(kind: type[Exception], text: str) -> pytest.RaisesExc[Exception]:
    return pytest.raises(kind, match=f"^{re.escape(text)}")


def test_a_bad_choice_or_number_type_is_refused_before_a_price_off_its_band() -> None:
    with _refusal(ValueError, "time_in_force must be one of 'gtc', 'gfd', not 'GTC'"):
        quantity_order(
            "ABCD",
            "1",
            "buy",
            limit_price="0.37733",
            time_in_force="GTC",
            market_hours="regular_hours",
        )
    with _refusal(TypeError, "quantity must be a Decimal, a str or an int, not float"):
        quantity_order("ABCD", 0.5, "buy", limit_price="1.001", **REGULAR)


def test_a_fractional_market_quantity_outside_regular_hours_raises_the_session_refusal() -> None:
    with _refusal(
        ValueError,
        "market_hours is 'extended_hours', but this library sends only limit orders outside",
    ):
        quantity_order("ABCD", "0.5", "buy", time_in_force="gtc", market_hours="extended_hours")


def test_a_bad_symbol_comes_before_a_bad_number() -> None:
    with _refusal(TypeError, "symbol must be a str, not NoneType"):
        quantity_order(None, 0.5, "buy", **REGULAR)
    with _refusal(ValueError, "symbol must not be empty or blank"):
        dollar_order(" ", "0", "buy", **REGULAR)
    with _refusal(TypeError, "symbol must be a str, not int"):
        trailing_order(1, "0", "buy", "0", trail_type="x", **REGULAR)


def test_a_bad_number_comes_before_a_bad_choice() -> None:
    with _refusal(ValueError, "quantity must be greater than zero, not 0"):
        quantity_order("ABCD", "0", "BUY", **REGULAR)
    with _refusal(ValueError, "amount_in_dollars must be greater than zero, not -1"):
        dollar_order("ABCD", "-1", "short", time_in_force="day", market_hours="24h")
    with _refusal(ValueError, "trail_amount must be greater than zero, not 0.00"):
        trailing_order("ABCD", "1", "short", "0.00", trail_type="x", **REGULAR)


def test_the_numbers_are_checked_in_signature_order() -> None:
    with _refusal(ValueError, "quantity must be greater than zero"):
        quantity_order("ABCD", "0", "buy", limit_price="0", stop_price="0", **REGULAR)
    with _refusal(ValueError, "limit_price must be greater than zero"):
        quantity_order("ABCD", "1", "buy", limit_price="0", stop_price="0", **REGULAR)
    with _refusal(TypeError, "stop_price must be a Decimal"):
        quantity_order("ABCD", "1", "buy", limit_price="1", stop_price=1.0, **REGULAR)
    with _refusal(ValueError, "quantity must be greater than zero"):
        trailing_order("ABCD", "0", "buy", "0", trail_type="amount", **REGULAR)


def test_the_choices_are_checked_in_signature_order() -> None:
    with _refusal(ValueError, "side must be one of"):
        quantity_order("ABCD", "1", "BUY", time_in_force="GTC", market_hours="24h")
    with _refusal(ValueError, "time_in_force must be one of"):
        quantity_order("ABCD", "1", "buy", time_in_force="GTC", market_hours="24h")
    with _refusal(ValueError, "market_hours must be one of"):
        dollar_order("ABCD", "1", "buy", time_in_force="gfd", market_hours="24h")
    with _refusal(ValueError, "side must be one of"):
        trailing_order(
            "ABCD", "1", "short", "5", trail_type="x", time_in_force="y", market_hours="z"
        )
    with _refusal(ValueError, "trail_type must be one of"):
        trailing_order("ABCD", "1", "buy", "5", trail_type="x", time_in_force="y", market_hours="z")
    with _refusal(ValueError, "time_in_force must be one of"):
        trailing_order(
            "ABCD", "1", "buy", "5", trail_type="amount", time_in_force="y", market_hours="z"
        )
    with _refusal(ValueError, "market_hours must be one of"):
        trailing_order(
            "ABCD", "1", "buy", "5", trail_type="amount", time_in_force="gtc", market_hours="z"
        )


def test_a_choice_comes_before_the_whole_share_rule() -> None:
    with _refusal(ValueError, "market_hours must be one of"):
        quantity_order("ABCD", "2.5", "buy", limit_price="1", time_in_force="gtc", market_hours="x")


def test_the_whole_share_rule_comes_before_the_price_band() -> None:
    with _refusal(ValueError, "quantity must be a whole number of shares, not 2.5: a limit order"):
        quantity_order("ABCD", "2.5", "buy", limit_price="0.37733", **REGULAR)


def test_both_stop_limit_prices_off_their_band_are_named_together() -> None:
    with _refusal(
        ValueError,
        "limit_price is 0.37733, but prices below $1 take at most 4 decimal places; "
        "stop_price is 1.005, but prices from $1 up take at most 2 decimal places",
    ):
        quantity_order("ABCD", "1", "buy", limit_price="0.37733", stop_price="1.005", **REGULAR)


def test_the_session_rule_comes_before_the_price_band() -> None:
    with _refusal(ValueError, "market_hours is 'all_day_hours', but this library sends only"):
        quantity_order(
            "ABCD",
            "1",
            "buy",
            stop_price="0.37733",
            time_in_force="gtc",
            market_hours="all_day_hours",
        )


def test_a_quantity_past_6_places_is_refused_on_a_market_order() -> None:
    with _refusal(
        ValueError, "quantity is 0.0000001, but a quantity takes at most 6 decimal places"
    ):
        quantity_order("ABCD", "0.0000001", "buy", **REGULAR)


@pytest.mark.parametrize("side", SIDES)
def test_a_market_order_built_with_gtc_is_refused(side: Side) -> None:
    gtc_market = f"time_in_force 'gtc' is refused for a market {side}"
    with _refusal(ValueError, gtc_market):
        quantity_order("ABCD", "1", side, **REGULAR)
    with _refusal(ValueError, gtc_market):
        dollar_order("ABCD", "1", side, **REGULAR)


@pytest.mark.parametrize("side", SIDES)
def test_gtc_is_accepted_on_every_kind_but_a_market_order(side: Side) -> None:
    assert quantity_order("ABCD", "1", side, limit_price="1", **REGULAR).kind == "limit"
    assert quantity_order("ABCD", "1", side, stop_price="1", **REGULAR).kind == "stop_loss"
    assert (
        trailing_order("ABCD", "1", side, "50", trail_type="percentage", **REGULAR).kind
        == "trailing_stop"
    )


def test_the_session_rule_comes_before_the_market_time_in_force_rule() -> None:
    with _refusal(ValueError, "market_hours is 'extended_hours', but this library sends only"):
        quantity_order("ABCD", "1", "sell", time_in_force="gtc", market_hours="extended_hours")


@pytest.mark.parametrize("market_hours", ["extended_hours", "all_day_hours"])
def test_the_session_rule_refuses_every_non_limit_kind_outside_regular_hours(
    market_hours: Session,
) -> None:
    refused = f"market_hours is {market_hours!r}, but this library sends only limit orders outside"
    hours: Timing = {"time_in_force": "gfd", "market_hours": market_hours}
    with _refusal(ValueError, refused):
        quantity_order("ABCD", "1", "buy", **hours)
    with _refusal(ValueError, refused):
        quantity_order("ABCD", "1", "buy", stop_price="1", **hours)
    with _refusal(ValueError, refused):
        quantity_order("ABCD", "1", "buy", limit_price="1", stop_price="1", **hours)
    with _refusal(ValueError, refused):
        dollar_order("ABCD", "1", "buy", **hours)
    with _refusal(ValueError, refused):
        trailing_order("ABCD", "1", "buy", "5", trail_type="amount", **hours)


def test_a_by_dollar_amount_under_one_dollar_is_refused() -> None:
    with _refusal(ValueError, "amount_in_dollars must be at least $1, not 0.5"):
        dollar_order("ABCD", "0.5", "buy", time_in_force="gfd", market_hours="regular_hours")


def test_the_dollar_minimum_comes_before_the_market_sell_rule() -> None:
    with _refusal(ValueError, "amount_in_dollars must be at least $1, not 0.99"):
        dollar_order("ABCD", "0.99", "sell", **REGULAR)


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_a_by_dollar_amount_past_whole_cents_is_refused(side: str) -> None:
    with _refusal(
        ValueError, "amount_in_dollars is 1.005, but a dollar amount takes at most 2 decimal places"
    ):
        dollar_order("ABCD", "1.005", side, **REGULAR)


def test_a_fractional_trailing_quantity_is_refused() -> None:
    with _refusal(
        ValueError, "quantity must be a whole number of shares, not 0.5: a trailing-stop order"
    ):
        trailing_order("ABCD", "0.5", "sell", "50", trail_type="percentage", **REGULAR)


def test_the_session_rule_comes_before_the_whole_share_rule_on_a_trailing_stop() -> None:
    with _refusal(ValueError, "market_hours is 'extended_hours', but this library sends only"):
        trailing_order(
            "ABCD",
            "0.5",
            "sell",
            "50",
            trail_type="percentage",
            time_in_force="gtc",
            market_hours="extended_hours",
        )
