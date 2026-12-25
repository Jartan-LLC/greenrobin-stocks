"""The one stage-1 check sequence: which refusal a call with two mistakes sees, on both clients.

Every builder runs ``check_order``'s steps (``checks``' module docstring numbers them), each
the steps its kind has:

- ``quantity_order`` (the market, limit, stop-loss and stop-limit methods, and ``order``):
  symbol; quantity, limit_price, stop_price; side, time_in_force, market_hours; session;
  whole share and quantity places; price band; market time in force.
- ``dollar_order`` (the fractional-by-price methods): symbol; amount_in_dollars; side,
  time_in_force, market_hours; session; dollar minimum, then whole cents; market time in force.
- ``trailing_order`` (the trailing-stop methods): symbol; quantity, trail_amount; side,
  trail_type, time_in_force, market_hours; session; whole share. A trailing stop isn't a
  market order, so the market time-in-force rule passes it by kind.
- ``tax_lot_sale`` (``order_sell_tax_lot``): symbol; lots, limit_price; time_in_force,
  market_hours; session; each lot's whole share and places; price band (a limit sell); market
  time in force (a market sell).

Each case makes two consecutive steps' mistakes in one call and asserts the earlier step's
refusal, with nothing sent. A market order has no band step, so no case pairs it with one.
The session rule reads ``market_hours``, the last choice, so its case with the choices puts
the choice mistake in ``time_in_force``.
"""

import ast
import itertools
import re
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._stock_orders._placement import checks
from greenrobin_stocks._stock_orders._tax_lots import lots
from tests.conftest import HttpMock
from tests.stock_orders.placement.support import SYMBOL, answer_placement, posted

pytestmark = pytest.mark.unit

Refusal = tuple[type[Exception], str]

LOTS = [{"open_lot_id": "lot-0a1b2c3d", "quantity": "10"}]
FRACTIONAL_LOTS = [*LOTS, {"open_lot_id": "lot-4e5f6a7b", "quantity": "0.5"}]
TOO_FINE_LOTS = [{"open_lot_id": "lot-0a1b2c3d", "quantity": "0.0000001"}]

SYMBOL_TYPE = (TypeError, "symbol must be a str, not NoneType")
SYMBOL_EMPTY = (ValueError, "symbol must not be empty or blank")
QUANTITY = (ValueError, "quantity must be greater than zero, not 0")
LIMIT = (ValueError, "limit_price must be greater than zero, not 0")
STOP = (ValueError, "stop_price must be greater than zero, not 0")
SIDE = (ValueError, "side must be one of 'buy', 'sell', not 'short'")
TIME_IN_FORCE = (ValueError, "time_in_force must be one of 'gtc', 'gfd', not 'day'")
LIMIT_WHOLE = (
    ValueError,
    "quantity must be a whole number of shares, not 2.5: a limit order takes whole shares",
)
LIMIT_WHOLE_OUTSIDE = (
    ValueError,
    "quantity must be a whole number of shares, not 0.5: a limit order takes whole shares, and "
    "orders outside regular hours take whole shares",
)
PLACES = (ValueError, "quantity is 0.0000001, but a quantity takes at most 6 decimal places")
BAND = (ValueError, "limit_price is 0.37733, but prices below $1 take at most 4 decimal places")
MARKET_SELL_GTC = (
    ValueError,
    "time_in_force 'gtc' is refused for a market sell, which takes 'gfd': pass "
    'time_in_force="gfd"',
)
CENTS = (
    ValueError,
    "amount_in_dollars is 1.005, but a dollar amount takes at most 2 decimal places",
)
EXTENDED = (
    ValueError,
    "market_hours is 'extended_hours', but this library sends only limit orders outside regular "
    "hours",
)

QUANTITY_CALL: dict[str, Any] = {"symbol": SYMBOL, "quantity": "10", "side": "buy"}
DOLLAR_CALL: dict[str, Any] = {"symbol": SYMBOL, "amount_in_dollars": "5"}
TRAILING_CALL: dict[str, Any] = {
    "symbol": SYMBOL,
    "quantity": "10",
    "side": "sell",
    "trail_amount": "50",
    "trail_type": "percentage",
}
TAX_LOT_CALL: dict[str, Any] = {"symbol": SYMBOL, "lots": LOTS}


def case(
    name: str,
    call: dict[str, Any],
    first: Refusal,
    case_id: str,
    **mistakes: object,
) -> Any:
    return pytest.param(name, {**call, **mistakes}, first, id=f"{name}-{case_id}")


PAIRS = [
    # quantity_order, through order
    case("order", QUANTITY_CALL, SYMBOL_TYPE, "symbol-quantity", symbol=None, quantity="0"),
    case("order", QUANTITY_CALL, QUANTITY, "quantity-limit", quantity="0", limit_price="0"),
    case("order", QUANTITY_CALL, LIMIT, "limit-stop", limit_price="0", stop_price="0"),
    case("order", QUANTITY_CALL, STOP, "stop-side", stop_price="0", side="short"),
    case("order", QUANTITY_CALL, SIDE, "side-tif", side="short", time_in_force="day"),
    case(
        "order", QUANTITY_CALL, TIME_IN_FORCE, "tif-hours", time_in_force="day", market_hours="24h"
    ),
    case(
        "order",
        QUANTITY_CALL,
        TIME_IN_FORCE,
        "tif-session",
        time_in_force="day",
        market_hours="extended_hours",
    ),
    case(
        "order",
        QUANTITY_CALL,
        EXTENDED,
        "session-whole-share",
        market_hours="extended_hours",
        quantity="2.5",
        stop_price="1",
    ),
    case(
        "order",
        QUANTITY_CALL,
        LIMIT_WHOLE,
        "whole-share-band",
        quantity="2.5",
        limit_price="0.37733",
    ),
    case(
        "order",
        QUANTITY_CALL,
        PLACES,
        "places-market-tif",
        quantity="0.0000001",
        time_in_force="gtc",
    ),
    # dollar_order, through order_buy_fractional_by_price
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        SYMBOL_EMPTY,
        "symbol-amount",
        symbol=" ",
        amount_in_dollars="0",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        (ValueError, "amount_in_dollars must be greater than zero, not 0"),
        "amount-tif",
        amount_in_dollars="0",
        time_in_force="day",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        TIME_IN_FORCE,
        "tif-hours",
        time_in_force="day",
        market_hours="24h",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        TIME_IN_FORCE,
        "tif-session",
        time_in_force="day",
        market_hours="extended_hours",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        EXTENDED,
        "session-minimum",
        market_hours="extended_hours",
        amount_in_dollars="0.5",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        (ValueError, "amount_in_dollars must be at least $1, not 0.005"),
        "minimum-cents",
        amount_in_dollars="0.005",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        (ValueError, "amount_in_dollars must be at least $1, not 0.5"),
        "minimum-market-tif",
        amount_in_dollars="0.5",
        time_in_force="gtc",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        CENTS,
        "cents-market-tif",
        amount_in_dollars="1.005",
        time_in_force="gtc",
    ),
    case(
        "order_sell_fractional_by_price",
        DOLLAR_CALL,
        CENTS,
        "cents-market-tif",
        amount_in_dollars="1.005",
        time_in_force="gtc",
    ),
    # trailing_order, through order_trailing_stop
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        SYMBOL_TYPE,
        "symbol-quantity",
        symbol=None,
        quantity="0",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        QUANTITY,
        "quantity-trail",
        quantity="0",
        trail_amount="0",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        (ValueError, "trail_amount must be greater than zero, not 0"),
        "trail-side",
        trail_amount="0",
        side="short",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        SIDE,
        "side-trail-type",
        side="short",
        trail_type="x",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        (ValueError, "trail_type must be one of 'amount', 'percentage', not 'x'"),
        "trail-type-tif",
        trail_type="x",
        time_in_force="day",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        TIME_IN_FORCE,
        "tif-hours",
        time_in_force="day",
        market_hours="24h",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        TIME_IN_FORCE,
        "tif-session",
        time_in_force="day",
        market_hours="extended_hours",
    ),
    case(
        "order_trailing_stop",
        TRAILING_CALL,
        EXTENDED,
        "session-whole-share",
        market_hours="extended_hours",
        quantity="0.5",
    ),
    # tax_lot_sale, through order_sell_tax_lot
    case("order_sell_tax_lot", TAX_LOT_CALL, SYMBOL_TYPE, "symbol-lots", symbol=None, lots=[]),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        (ValueError, "lots is empty: pass at least one lot"),
        "lots-limit",
        lots=[],
        limit_price="0",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        LIMIT,
        "limit-tif",
        limit_price="0",
        time_in_force="day",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        TIME_IN_FORCE,
        "tif-hours",
        time_in_force="day",
        market_hours="24h",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        TIME_IN_FORCE,
        "tif-session",
        time_in_force="day",
        market_hours="extended_hours",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        EXTENDED,
        "session-whole-share",
        market_hours="extended_hours",
        lots=FRACTIONAL_LOTS,
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        (
            ValueError,
            'lots[1]["quantity"] must be a whole number of shares, not 0.5: a limit order takes '
            "whole shares",
        ),
        "whole-share-band",
        lots=FRACTIONAL_LOTS,
        limit_price="0.37733",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        (
            ValueError,
            'lots[0]["quantity"] is 0.0000001, but a quantity takes at most 6 decimal places',
        ),
        "places-market-tif",
        lots=TOO_FINE_LOTS,
        time_in_force="gtc",
    ),
]


@pytest.mark.parametrize(("name", "arguments", "first"), PAIRS)
def test_two_mistakes_at_consecutive_steps_raise_the_earlier_steps_refusal(
    client: Client, http: HttpMock, name: str, arguments: dict[str, Any], first: Refusal
):
    error, message = first
    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        getattr(client, name)(**arguments)

    assert http.calls == []


# Outside regular hours the session rule comes before the whole-share, band, dollar-minimum and
# market time-in-force steps, so only a limit order reaches the whole-share refusal there

HALF = {"quantity": "0.5", "market_hours": "extended_hours"}
# The side-named methods take no side.
SIDED_CALL: dict[str, Any] = {"symbol": SYMBOL, "quantity": "10"}
SIDED_TRAILING_CALL: dict[str, Any] = {
    "symbol": SYMBOL,
    "trail_amount": "50",
    "trail_type": "percentage",
}
HALF_LOT = [{"open_lot_id": "lot-0a1b2c3d", "quantity": "0.5"}]

SESSION_FIRST = [
    case("order_sell_market", {"symbol": SYMBOL}, EXTENDED, "fractional", **HALF),
    case("order_buy_fractional_by_quantity", {"symbol": SYMBOL}, EXTENDED, "fractional", **HALF),
    case(
        "order_sell_stop_loss",
        {"symbol": SYMBOL, "stop_price": "1"},
        EXTENDED,
        "fractional",
        **HALF,
    ),
    case(
        "order_buy_stop_limit",
        {"symbol": SYMBOL, "limit_price": "1", "stop_price": "1"},
        EXTENDED,
        "fractional",
        **HALF,
    ),
    case("order_sell_trailing_stop", SIDED_TRAILING_CALL, EXTENDED, "fractional", **HALF),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        EXTENDED,
        "fractional-market",
        lots=HALF_LOT,
        market_hours="extended_hours",
    ),
    case(
        "order_sell_limit",
        {"symbol": SYMBOL, "limit_price": "1"},
        LIMIT_WHOLE_OUTSIDE,
        "fractional",
        **HALF,
    ),
    case(
        "order_sell_stop_loss",
        SIDED_CALL,
        EXTENDED,
        "band",
        stop_price="0.37733",
        market_hours="extended_hours",
    ),
    case(
        "order_buy_market",
        SIDED_CALL,
        EXTENDED,
        "gtc",
        time_in_force="gtc",
        market_hours="extended_hours",
    ),
    case(
        "order_buy_fractional_by_price",
        DOLLAR_CALL,
        EXTENDED,
        "gtc",
        time_in_force="gtc",
        market_hours="extended_hours",
    ),
    case(
        "order_sell_tax_lot",
        TAX_LOT_CALL,
        EXTENDED,
        "gtc",
        time_in_force="gtc",
        market_hours="extended_hours",
    ),
]


@pytest.mark.parametrize(("name", "arguments", "first"), SESSION_FIRST)
def test_outside_regular_hours_the_session_rule_refuses_before_the_later_steps(
    client: Client, http: HttpMock, name: str, arguments: dict[str, Any], first: Refusal
):
    error, message = first
    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        getattr(client, name)(**arguments)

    assert http.calls == []


# The trailing stop skips the market time-in-force rule by its kind


@pytest.mark.parametrize("name", ["order_buy_trailing_stop", "order_sell_trailing_stop"])
def test_a_trailing_stop_with_gtc_a_whole_quantity_and_regular_hours_is_sent(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http)

    getattr(client, name)(SYMBOL, 10, "50", trail_type="percentage", time_in_force="gtc")

    assert posted(http)["time_in_force"] == "gtc"


@pytest.mark.parametrize("name", ["order_buy_trailing_stop", "order_sell_trailing_stop"])
def test_an_extended_hours_gtc_trailing_stop_is_refused_by_the_session_rule(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=f"^{re.escape(EXTENDED[1])}$"):
        getattr(client, name)(
            SYMBOL,
            10,
            "50",
            trail_type="percentage",
            time_in_force="gtc",
            market_hours="extended_hours",
        )

    assert http.calls == []


def test_a_market_order_with_gtc_is_refused_for_time_in_force(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=f"^{re.escape(MARKET_SELL_GTC[1])}$"):
        client.order_sell_market(SYMBOL, 10, time_in_force="gtc")

    assert http.calls == []


# The builders adapt to check_order and run no step themselves

BUILDERS = [
    pytest.param(Path(checks.__file__), "quantity_order", id="quantity_order"),
    pytest.param(Path(checks.__file__), "dollar_order", id="dollar_order"),
    pytest.param(Path(checks.__file__), "trailing_order", id="trailing_order"),
    pytest.param(Path(lots.__file__), "tax_lot_sale", id="tax_lot_sale"),
]
# check_order's step checks in the order the module's step list gives them.
STEP_ORDER = [
    "normalize_symbol",
    "check_choice",
    "check_session",
    "check_quantity",
    "check_prices",
    "check_dollar_minimum",
    "check_dollar_cents",
    "check_market_time_in_force",
]
STEP_CHECKS = set(STEP_ORDER)


def called_names(path: Path, function: str) -> list[str]:
    """The name of each function a module-level function's body calls, nested ones included.

    In source order: ``ast.walk`` goes breadth first, so a call inside a loop or a branch
    would otherwise come after every call at a shallower depth.
    """
    [definition] = [
        node
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name == function
    ]
    calls = sorted(
        (
            node.lineno,
            node.col_offset,
            node.func.id if isinstance(node.func, ast.Name) else node.func.attr,
        )
        for node in ast.walk(definition)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name | ast.Attribute)
    )
    return [name for _, _, name in calls]


@pytest.mark.parametrize(("path", "builder"), BUILDERS)
def test_each_builder_calls_check_order_once_and_no_step_check(path: Path, builder: str):
    called = called_names(path, builder)

    assert called.count("check_order") == 1
    assert sorted(set(called) & STEP_CHECKS) == []


def test_check_order_runs_the_step_checks_in_the_module_order():
    called = [
        name for name in called_names(Path(checks.__file__), "check_order") if name in STEP_CHECKS
    ]

    # One entry per run of calls: check_choice is called once per choice, one after another.
    assert [name for name, _ in itertools.groupby(called)] == STEP_ORDER
