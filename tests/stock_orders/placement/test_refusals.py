"""Every stage-1 refusal through the methods on both clients: nothing is sent.

The refusals that need no read, and their order. Each case runs on every method that takes the
argument named, and asserts the mock received no request: no account, instrument or quote read
and no POST.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.stock_orders.placement.support import (
    METHODS,
    NUMBERS,
    SECOND,
    URLS,
    answer_placement,
    arguments,
    parameters,
    taking,
)

pytestmark = pytest.mark.unit


def cases(argument: str, values: list[Any]) -> list[Any]:
    return [
        pytest.param(name, value, id=f"{name}-{value!r}")
        for name in taking(argument)
        for value in values
    ]


def refuse(
    client: Client,
    http: HttpMock,
    name: str,
    error: type[Exception],
    match: str,
    **overrides: object,
) -> pytest.ExceptionInfo[Exception]:
    with pytest.raises(error, match=match) as raised:
        getattr(client, name)(**arguments(name, **overrides))
    assert http.calls == []
    return raised


NUMBER_ARGUMENTS = ["quantity", "amount_in_dollars", "limit_price", "stop_price", "trail_amount"]


def number_cases(values: list[Any]) -> list[Any]:
    return [
        pytest.param(name, argument, value, id=f"{name}-{argument}-{value!r}")
        for argument in NUMBER_ARGUMENTS
        for name in taking(argument)
        for value in values
    ]


# Numbers


@pytest.mark.parametrize(("name", "argument", "value"), number_cases([0.38, 10.0]))
def test_a_float_raises_type_error_saying_how_to_pass_it(
    client: Client, http: HttpMock, name: str, argument: str, value: float
):
    refuse(
        client, http, name, TypeError, rf"^{argument} must be .*as a string", **{argument: value}
    )


@pytest.mark.parametrize(("name", "argument", "value"), number_cases([True, [1], b"1"]))
def test_a_bool_or_another_type_raises_type_error_naming_the_argument(
    client: Client, http: HttpMock, name: str, argument: str, value: object
):
    refuse(client, http, name, TypeError, rf"^{argument} must be a Decimal", **{argument: value})


# Only ``order`` reads a None price as no price; on a named method it would change the kind.
NAMED_NUMBERS = [
    pytest.param(name, argument, id=f"{name}-{argument}")
    for argument in NUMBER_ARGUMENTS
    for name in taking(argument)
    if not (name == "order" and argument in {"limit_price", "stop_price"})
]


@pytest.mark.parametrize(("name", "argument"), NAMED_NUMBERS)
def test_none_for_a_number_a_named_method_takes_raises_type_error(
    client: Client, http: HttpMock, name: str, argument: str
):
    refuse(
        client,
        http,
        name,
        TypeError,
        rf"^{argument} must be a Decimal, a str or an int, not NoneType$",
        **{argument: None},
    )


@pytest.mark.parametrize(
    ("name", "argument", "value"),
    number_cases(["abc", "NaN", "Infinity", Decimal("NaN"), Decimal("-Infinity")]),
)
def test_a_value_that_isnt_a_finite_number_raises_value_error_naming_the_argument(
    client: Client, http: HttpMock, name: str, argument: str, value: object
):
    refuse(client, http, name, ValueError, rf"^{argument}\b", **{argument: value})


@pytest.mark.parametrize(
    ("name", "argument", "value", "shown"),
    [
        pytest.param(name, argument, value, shown, id=f"{name}-{argument}-{shown}")
        for argument in NUMBER_ARGUMENTS
        for name in taking(argument)
        for value, shown in ((0, "0"), ("0.00", "0.00"), ("-1", "-1"), (Decimal("-0.38"), "-0.38"))
    ],
)
def test_zero_or_a_negative_number_raises_giving_the_value(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client, http: HttpMock, name: str, argument: str, value: object, shown: str
):
    refuse(
        client,
        http,
        name,
        ValueError,
        rf"^{argument} must be greater than zero, not {shown}$",
        **{argument: value},
    )


# Choices


@pytest.mark.parametrize(("name", "value"), cases("side", ["BUY", " buy", "short"]))
def test_a_side_outside_buy_and_sell_is_refused_listing_them(
    client: Client, http: HttpMock, name: str, value: object
):
    expected = f"side must be one of 'buy', 'sell', not {value!r}"

    raised = refuse(client, http, name, ValueError, "^side", side=value)

    assert str(raised.value) == expected


@pytest.mark.parametrize(("name", "value"), cases("time_in_force", ["GTC", "day", "ioc"]))
def test_a_time_in_force_outside_gtc_and_gfd_is_refused_listing_them(
    client: Client, http: HttpMock, name: str, value: object
):
    raised = refuse(client, http, name, ValueError, "^time_in_force", time_in_force=value)

    assert str(raised.value) == f"time_in_force must be one of 'gtc', 'gfd', not {value!r}"


@pytest.mark.parametrize(("name", "value"), cases("trail_type", ["percent", "Amount"]))
def test_a_trail_type_outside_its_values_is_refused_listing_them(
    client: Client, http: HttpMock, name: str, value: object
):
    raised = refuse(client, http, name, ValueError, "^trail_type", trail_type=value)

    assert str(raised.value) == f"trail_type must be one of 'amount', 'percentage', not {value!r}"


@pytest.mark.parametrize(("name", "value"), cases("market_hours", ["extended", "24h"]))
def test_a_market_hours_outside_the_three_sessions_is_refused_listing_them(
    client: Client, http: HttpMock, name: str, value: object
):
    raised = refuse(client, http, name, ValueError, "^market_hours", market_hours=value)

    assert str(raised.value) == (
        "market_hours must be one of 'regular_hours', 'extended_hours', 'all_day_hours', "
        f"not {value!r}"
    )


@pytest.mark.parametrize(
    ("name", "argument", "value"),
    [
        pytest.param(name, argument, value, id=f"{name}-{argument}-{value!r}")
        for argument, values in (
            ("side", [None, 1]),
            ("time_in_force", [None, 7]),
            ("trail_type", [None]),
            ("market_hours", [True]),
        )
        for name, value in (param.values for param in cases(argument, values))
    ],
)
def test_a_choice_that_isnt_a_str_raises_type_error_naming_its_type(
    client: Client, http: HttpMock, name: str, argument: str, value: object
):
    raised = refuse(client, http, name, TypeError, f"^{argument}", **{argument: value})

    assert str(raised.value) == f"{argument} must be a str, not {type(value).__name__}"


# Whole shares

WHOLE_SHARE_KINDS: dict[str, str] = {
    "order_buy_limit": "limit",
    "order_sell_limit": "limit",
    "order_buy_stop_loss": "stop-loss",
    "order_sell_stop_loss": "stop-loss",
    "order_buy_stop_limit": "stop-limit",
    "order_sell_stop_limit": "stop-limit",
    "order_buy_trailing_stop": "trailing-stop",
    "order_sell_trailing_stop": "trailing-stop",
    "order_trailing_stop": "trailing-stop",
}
# order with a price is a whole-share kind too.
ORDER_WITH_PRICES: list[tuple[str, dict[str, object]]] = [
    ("limit", {"limit_price": "0.38"}),
    ("stop-loss", {"stop_price": "0.38"}),
    ("stop-limit", {"limit_price": "0.38", "stop_price": "0.39"}),
]
SESSIONS_OUTSIDE = ["extended_hours", "all_day_hours"]


def whole_share_cases() -> list[Any]:
    return [
        *(
            pytest.param(name, words, {}, value, id=f"{name}-{value!r}")
            for name, words in WHOLE_SHARE_KINDS.items()
            for value in ("2.5", Decimal("0.1"))
        ),
        *(
            pytest.param("order", words, prices, value, id=f"order-{words}-{value!r}")
            for words, prices in ORDER_WITH_PRICES
            for value in ("2.5", Decimal("0.1"))
        ),
    ]


@pytest.mark.parametrize(("name", "words", "prices", "value"), whole_share_cases())
def test_a_fractional_quantity_on_a_whole_share_kind_is_refused_naming_the_kind(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    words: str,
    prices: dict[str, object],
    value: object,
):
    raised = refuse(client, http, name, ValueError, "^quantity", quantity=value, **prices)

    assert str(raised.value) == (
        f"quantity must be a whole number of shares, not {value}: a {words} order takes "
        "whole shares"
    )


# The session rule lets only a limit order through outside regular hours, so only a limit
# order reaches the whole-share rule there.
LIMIT_CALLS: list[tuple[str, dict[str, object]]] = [
    ("order_buy_limit", {}),
    ("order_sell_limit", {}),
    ("order", {"limit_price": "0.38"}),
]


@pytest.mark.parametrize(
    ("name", "prices", "session"),
    [(n, p, s) for n, p in LIMIT_CALLS for s in SESSIONS_OUTSIDE],
    ids=[f"{n}-{sorted(p)}-{s}" for n, p in LIMIT_CALLS for s in SESSIONS_OUTSIDE],
)
def test_a_fractional_limit_quantity_outside_regular_hours_is_refused_naming_the_session(
    client: Client, http: HttpMock, name: str, prices: dict[str, object], session: str
):
    raised = refuse(
        client, http, name, ValueError, "^quantity", quantity="0.5", market_hours=session, **prices
    )

    assert str(raised.value) == (
        "quantity must be a whole number of shares, not 0.5: a limit order takes whole shares, "
        "and orders outside regular hours take whole shares"
    )


# The symbol


@pytest.mark.parametrize(("name", "value"), cases("symbol", [None, 123]))
def test_a_symbol_that_isnt_a_string_raises_type_error_naming_it(
    client: Client, http: HttpMock, name: str, value: object
):
    refuse(client, http, name, TypeError, "^symbol", symbol=value)


@pytest.mark.parametrize(("name", "value"), cases("symbol", ["", "  "]))
def test_an_empty_symbol_raises_value_error_naming_it(
    client: Client, http: HttpMock, name: str, value: object
):
    refuse(client, http, name, ValueError, "^symbol", symbol=value)


@pytest.mark.parametrize("name", METHODS)
def test_valid_inputs_and_a_malformed_account_number_raise_the_selections_refusal(
    client: Client, http: HttpMock, name: str
):
    refuse(client, http, name, ValueError, "^account_number", account_number="9-1")


@pytest.mark.parametrize("name", METHODS)
def test_an_invalid_input_and_a_valid_account_number_raise_the_inputs_refusal(
    client: Client, http: HttpMock, name: str
):
    refuse(
        client, http, name, ValueError, "^time_in_force", time_in_force="day", account_number=SECOND
    )


# Prices and quantities off their increment, refused before any request


@pytest.mark.parametrize(
    ("name", "argument", "value", "band"),
    [
        pytest.param(name, argument, value, band, id=f"{name}-{argument}-{value}")
        for argument in ("limit_price", "stop_price")
        for name in taking(argument)
        for value, band in (
            ("0.37733", "prices below $1 take at most 4 decimal places"),
            ("0.00005", "prices below $1 take at most 4 decimal places"),
            ("0.99995", "prices below $1 take at most 4 decimal places"),
            ("1.001", "prices from $1 up take at most 2 decimal places"),
            ("353.565", "prices from $1 up take at most 2 decimal places"),
        )
    ],
)
def test_a_price_off_its_band_is_refused_naming_it_and_giving_the_value(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client, http: HttpMock, name: str, argument: str, value: str, band: str
):
    raised = refuse(client, http, name, ValueError, f"^{argument}", **{argument: value})

    assert str(raised.value) == f"{argument} is {value}, but {band}"


STOP_LIMITS: list[tuple[str, dict[str, object]]] = [
    ("order_buy_stop_limit", {}),
    ("order_sell_stop_limit", {}),
    ("order", {"side": "buy"}),
]


@pytest.mark.parametrize(("name", "extra"), STOP_LIMITS, ids=[n for n, _ in STOP_LIMITS])
def test_each_stop_limit_price_is_checked_in_its_own_band(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    raised = refuse(
        client,
        http,
        name,
        ValueError,
        "^stop_price",
        limit_price="0.9999",
        stop_price="1.005",
        **extra,
    )

    assert "limit_price" not in str(raised.value)


@pytest.mark.parametrize(("name", "extra"), STOP_LIMITS, ids=[n for n, _ in STOP_LIMITS])
def test_both_stop_limit_prices_off_their_band_are_named_together(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    raised = refuse(
        client,
        http,
        name,
        ValueError,
        "^limit_price",
        limit_price="0.37733",
        stop_price="1.005",
        **extra,
    )

    assert str(raised.value) == (
        "limit_price is 0.37733, but prices below $1 take at most 4 decimal places; "
        "stop_price is 1.005, but prices from $1 up take at most 2 decimal places"
    )


@pytest.mark.parametrize("name", taking("limit_price"))
def test_an_off_band_price_is_refused_before_the_account_read_whatever_the_tick(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, tick="0.05")

    refuse(client, http, name, ValueError, "^limit_price", limit_price="0.37733")


FRACTIONAL_METHODS = [
    "order_buy_market",
    "order_sell_market",
    "order_buy_fractional_by_quantity",
    "order_sell_fractional_by_quantity",
    "order",
]


@pytest.mark.parametrize(
    ("name", "value"),
    [(n, v) for n in FRACTIONAL_METHODS for v in ("0.0000001", "1.1234567")],
)
def test_a_quantity_past_6_decimal_places_is_refused_giving_the_value(
    client: Client, http: HttpMock, name: str, value: str
):
    raised = refuse(client, http, name, ValueError, "^quantity", quantity=value)

    assert (
        str(raised.value) == f"quantity is {value}, but a quantity takes at most 6 decimal places"
    )


@pytest.mark.parametrize(
    ("name", "value"), [(n, v) for n in taking("amount_in_dollars") for v in ("0.99", "0.5")]
)
def test_a_by_dollar_amount_under_one_dollar_is_refused(
    client: Client, http: HttpMock, name: str, value: str
):
    raised = refuse(client, http, name, ValueError, "^amount_in_dollars", amount_in_dollars=value)

    assert str(raised.value) == f"amount_in_dollars must be at least $1, not {value}"


@pytest.mark.parametrize(
    ("name", "value"),
    [(n, v) for n in taking("amount_in_dollars") for v in ("1.005", "12.3456", "1.001000")],
)
def test_a_by_dollar_amount_past_whole_cents_is_refused_not_rounded(
    client: Client, http: HttpMock, name: str, value: str
):
    raised = refuse(client, http, name, ValueError, "^amount_in_dollars", amount_in_dollars=value)

    assert str(raised.value) == (
        f"amount_in_dollars is {value}, but a dollar amount takes at most 2 decimal places"
    )


MARKET_ORDERS: list[tuple[str, str, dict[str, object]]] = [
    ("order_buy_market", "buy", {}),
    ("order_buy_fractional_by_quantity", "buy", {}),
    ("order_buy_fractional_by_price", "buy", {}),
    ("order", "buy", {"side": "buy"}),
    ("order_sell_market", "sell", {}),
    ("order_sell_fractional_by_quantity", "sell", {}),
    ("order_sell_fractional_by_price", "sell", {}),
    ("order", "sell", {"side": "sell"}),
]


@pytest.mark.parametrize(
    ("name", "side", "overrides"), MARKET_ORDERS, ids=[f"{n}-{s}" for n, s, _ in MARKET_ORDERS]
)
def test_gtc_on_a_market_order_is_refused_telling_the_caller_to_pass_gfd(
    client: Client, http: HttpMock, name: str, side: str, overrides: dict[str, object]
):
    raised = refuse(
        client, http, name, ValueError, "^time_in_force", time_in_force="gtc", **overrides
    )

    assert str(raised.value) == (
        f"time_in_force 'gtc' is refused for a market {side}, which takes 'gfd': "
        'pass time_in_force="gfd"'
    )


LIMIT_METHODS = {"order_buy_limit", "order_sell_limit"}
NOT_LIMIT: list[tuple[str, dict[str, object]]] = [
    *((name, {}) for name in METHODS if name not in {*LIMIT_METHODS, "order"}),
    ("order", {}),
    ("order", {"stop_price": "0.38"}),
    ("order", {"limit_price": "0.38", "stop_price": "0.39"}),
]


# The session rule runs before the whole-share rule: a fractional quantity gets it too.
NOT_LIMIT_CALLS = [
    (name, {**overrides, **quantity}, session)
    for name, overrides in NOT_LIMIT
    for quantity in (
        [{"quantity": 10}, {"quantity": "0.5"}] if "quantity" in parameters(name) else [{}]
    )
    for session in SESSIONS_OUTSIDE
]


@pytest.mark.parametrize(
    ("name", "overrides", "session"),
    NOT_LIMIT_CALLS,
    ids=[f"{n}-{sorted(o.items())}-{s}" for n, o, s in NOT_LIMIT_CALLS],
)
def test_any_kind_but_a_limit_order_is_refused_outside_regular_hours(
    client: Client, http: HttpMock, name: str, overrides: dict[str, object], session: str
):
    raised = refuse(
        client, http, name, ValueError, "^market_hours", market_hours=session, **overrides
    )

    assert str(raised.value) == (
        f"market_hours is {session!r}, but this library sends only limit orders outside regular hours"
    )


def test_the_session_cases_name_every_method_but_the_two_limits():
    names = {name for name, _ in NOT_LIMIT}

    assert names == set(METHODS) - LIMIT_METHODS


# Refusal order through the methods


def test_a_fractional_limit_quantity_is_refused_before_a_price_off_its_band(
    client: Client, http: HttpMock
):
    refuse(
        client,
        http,
        "order_buy_limit",
        ValueError,
        "^quantity must be a whole",
        quantity="2.5",
        limit_price="0.37733",
    )


def test_a_fractional_market_quantity_outside_regular_hours_raises_the_session_refusal(
    client: Client, http: HttpMock
):
    refuse(
        client,
        http,
        "order_buy_market",
        ValueError,
        "^market_hours is 'extended_hours', but this library sends only limit orders outside",
        quantity="0.5",
        market_hours="extended_hours",
    )


# Built-in classes, and no account number in a message or a record

PLANTED = (*NUMBERS, *URLS)
ONE_OF_EACH: list[tuple[str, type[Exception], dict[str, object]]] = [
    ("order_buy_limit", TypeError, {"limit_price": 0.38}),
    ("order_buy_limit", ValueError, {"limit_price": "abc"}),
    ("order_buy_limit", ValueError, {"limit_price": "-1"}),
    ("order_buy_limit", ValueError, {"time_in_force": "day"}),
    ("order_trailing_stop", ValueError, {"side": "short"}),
    ("order_buy_limit", ValueError, {"quantity": "2.5"}),
    ("order_buy_market", ValueError, {"quantity": "0.0000001"}),
    ("order_buy_limit", ValueError, {"limit_price": "0.37733"}),
    ("order_buy_fractional_by_price", ValueError, {"amount_in_dollars": "0.5"}),
    ("order_sell_market", ValueError, {"time_in_force": "gtc"}),
    ("order_buy_market", ValueError, {"time_in_force": "gtc"}),
    ("order_buy_stop_loss", ValueError, {"market_hours": "extended_hours"}),
    ("order_buy_market", TypeError, {"symbol": None}),
    ("order_buy_market", ValueError, {"account_number": f"{NUMBERS[1]}/"}),
    ("order_buy_market", TypeError, {"account_number": int(NUMBERS[1])}),
]


@pytest.mark.parametrize(
    ("name", "error", "overrides"),
    ONE_OF_EACH,
    ids=[f"{n}-{min(o)}-{e.__name__}" for n, e, o in ONE_OF_EACH],
)
def test_each_refusal_is_the_built_in_class_and_carries_no_account_number(
    client: Client, http: HttpMock, name: str, error: type[Exception], overrides: dict[str, object]
):
    with pytest.raises(error) as raised, leak_check(*PLANTED):
        getattr(client, name)(**arguments(name, **overrides))

    assert type(raised.value) is error
    assert http.calls == []
