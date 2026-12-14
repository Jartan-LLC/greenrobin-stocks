"""The per-kind table: each kind's prices class, body ``type`` and ``trigger``, from one row.

A single-leg spec holds its prices as one value whose class is the order's kind, so a kind and
prices that disagree have no spec to live in: a limit price value has no field for a stop price.
"""

from decimal import Decimal
from typing import Any, get_args

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._option_orders._placement.checks import (
    ORDER_KINDS,
    TIMES_IN_FORCE,
    CallerPrice,
    LimitPrices,
    MarketPrices,
    OrderKind,
    RawOptionId,
    RawPrice,
    SingleLegArgs,
    StopLimitPrices,
    TimeInForce,
    single_leg_order,
)
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    LISTING,
    OPTION_ID,
    answer_placement,
    call,
    lookup_requests,
    order_post,
    requests,
)

pytestmark = pytest.mark.unit

LIMIT = CallerPrice("limit_price", Decimal("0.40"))
STOP = CallerPrice("stop_price", Decimal("0.35"))


# A spec whose kind and prices disagree can't be built


def test_a_limit_price_value_given_a_stop_price_raises_type_error():
    with pytest.raises(TypeError, match="unexpected keyword argument 'stop'"):
        LimitPrices(LIMIT, stop=STOP)  # pyright: ignore[reportCallIssue]


def test_a_market_price_value_given_a_limit_price_raises_type_error():
    with pytest.raises(TypeError, match="takes 1 positional argument but 2 were given"):
        MarketPrices(LIMIT)  # pyright: ignore[reportCallIssue]


def test_each_price_class_holds_exactly_its_kinds_prices():
    assert (LimitPrices(LIMIT).limit, LimitPrices(LIMIT).stop) == (LIMIT, None)
    assert (StopLimitPrices(LIMIT, STOP).limit, StopLimitPrices(LIMIT, STOP).stop) == (LIMIT, STOP)
    assert (MarketPrices().limit, MarketPrices().stop) == (None, None)


# One table, one row per kind


def test_the_table_has_one_row_per_kind_with_its_type_trigger_and_prices_class():
    rows = {
        kind: (rule.order_type, rule.trigger, rule.prices) for kind, rule in ORDER_KINDS.items()
    }

    assert rows == {
        "limit": ("limit", "immediate", LimitPrices),
        "stop_limit": ("limit", "stop", StopLimitPrices),
        "market": ("market", "immediate", MarketPrices),
    }
    assert tuple(ORDER_KINDS) == get_args(OrderKind)


@pytest.mark.parametrize(
    ("kind", "limit_price", "stop_price"),
    [
        ("limit", RawPrice("price", "0.35"), None),
        ("stop_limit", RawPrice("limit_price", "0.40"), RawPrice("stop_price", "0.35")),
        ("market", None, None),
    ],
)
def test_single_leg_order_builds_each_kinds_prices_class_from_the_table(
    kind: OrderKind, limit_price: RawPrice | None, stop_price: RawPrice | None
):
    args = SingleLegArgs(
        quantity=1,
        position_effect="open",
        credit_or_debit="debit",
        limit_price=limit_price,
        stop_price=stop_price,
        account_number=None,
        time_in_force="gfd",
    )

    spec = single_leg_order("buy", kind, RawOptionId(OPTION_ID), args)

    assert type(spec.prices) is ORDER_KINDS[kind].prices
    assert spec.kind == kind
    given = [price for price in (limit_price, stop_price) if price is not None]
    held = [price for price in (spec.prices.limit, spec.prices.stop) if price is not None]
    assert held == [CallerPrice(price.name, Decimal(str(price.value))) for price in given]


# The body's type and trigger come from the kind's row, on both clients


@pytest.mark.parametrize(
    ("name", "kind", "sent"),
    [
        ("order_buy_option_limit", "limit", ("limit", "immediate")),
        ("order_buy_option_stop_limit", "stop_limit", ("limit", "stop")),
        ("order_buy_option_market", "market", ("market", "immediate")),
        ("order_sell_option_limit_by_id", "limit", ("limit", "immediate")),
        ("order_sell_option_stop_limit_by_id", "stop_limit", ("limit", "stop")),
        ("order_sell_option_market_by_id", "market", ("market", "immediate")),
    ],
)
def test_each_kinds_post_sends_its_rows_type_and_trigger(
    client: Client, http: HttpMock, name: str, kind: OrderKind, sent: tuple[str, str]
):
    answer_placement(http, name)

    call(client, name)

    made = requests(http)
    assert made == [*lookup_requests(name), LISTING, order_post(made[-1][3])]
    body: dict[str, Any] = made[-1][3]
    rule = ORDER_KINDS[kind]
    assert (body["type"], body["trigger"]) == sent == (rule.order_type, rule.trigger)


# The time in force


def test_times_in_force_holds_the_literals_values_in_order():
    assert TIMES_IN_FORCE == get_args(TimeInForce) == ("gtc", "gfd", "ioc", "opg")
