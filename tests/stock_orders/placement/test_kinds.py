"""Each order kind's body, the result model, the login guard and an unknown symbol.

Each case runs on both clients.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    LoginRequiredError,
    StockOrder,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS
from tests.conftest import HttpMock, posts
from tests.stock_orders.placement.support import (
    CALLS,
    LISTING_REQUEST,
    SYMBOL,
    Call,
    answer_listing,
    answer_placement,
    arguments,
    call_ids,
    instrument_request,
    order_answer,
    page,
    posted,
    quote_request,
    requests,
)

pytestmark = pytest.mark.unit

QUOTE_FIELDS = ("ask_price", "bid_price", "bid_ask_timestamp", "order_form_version")


def placed(client: Client, http: HttpMock, name: str, **overrides: object) -> dict[str, Any]:
    answer_placement(http)
    getattr(client, name)(**arguments(name, **overrides))
    return posted(http)


def kind(body: dict[str, Any]) -> tuple[object, object]:
    return body["type"], body["trigger"]


Case = tuple[str, dict[str, object]]


def ids(cases: list[Case]) -> list[str]:
    return [f"{name}-{sorted(extra.items())}" for name, extra in cases]


MARKET_BUYS: list[Case] = [
    ("order_buy_market", {}),
    ("order_buy_fractional_by_quantity", {}),
    ("order", {"side": "buy"}),
]
DOLLAR_BUYS: list[Case] = [("order_buy_fractional_by_price", {})]
MARKET_SELLS: list[Case] = [
    ("order_sell_market", {}),
    ("order_sell_fractional_by_quantity", {}),
    ("order_sell_fractional_by_price", {}),
    ("order", {"side": "sell", "time_in_force": "gfd"}),
]
STOP_LOSS_BUYS: list[Case] = [
    ("order_buy_stop_loss", {"stop_price": "0.4"}),
    ("order", {"side": "buy", "stop_price": "0.4"}),
]
STOP_LOSS_SELLS: list[Case] = [
    ("order_sell_stop_loss", {"stop_price": "0.37"}),
    ("order", {"side": "sell", "stop_price": "0.37"}),
]
STOP_LIMITS: list[Case] = [
    ("order_buy_stop_limit", {"limit_price": "0.41", "stop_price": "0.4"}),
    ("order_sell_stop_limit", {"limit_price": "0.36", "stop_price": "0.37"}),
    ("order", {"side": "buy", "limit_price": "0.41", "stop_price": "0.4"}),
    ("order", {"side": "sell", "limit_price": "0.36", "stop_price": "0.37"}),
]
LIMITS: list[Case] = [
    ("order_buy_limit", {"limit_price": "0.3800"}),
    ("order_sell_limit", {"limit_price": "0.3800"}),
    ("order", {"side": "buy", "limit_price": "0.3800"}),
    ("order", {"side": "sell", "limit_price": "0.3800"}),
]
TRAILING_SELLS: list[Case] = [
    ("order_sell_trailing_stop", {}),
    ("order_trailing_stop", {"side": "sell"}),
]
TRAILING_BUYS: list[Case] = [
    ("order_buy_trailing_stop", {}),
    ("order_trailing_stop", {"side": "buy"}),
]
SESSIONS = ["regular_hours", "extended_hours", "all_day_hours"]


@pytest.mark.parametrize(("name", "extra"), MARKET_BUYS, ids=ids(MARKET_BUYS))
def test_a_market_buy_is_a_limit_at_the_collar_with_the_preset_percent_limit(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("limit", "immediate")
    assert (body["price"], body["preset_percent_limit"]) == ("0.3813", "0.05")
    assert "stop_price" not in body


@pytest.mark.parametrize(("name", "extra"), DOLLAR_BUYS, ids=ids(DOLLAR_BUYS))
def test_a_dollar_buy_is_an_immediate_market_order_with_no_price_or_collar(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("market", "immediate")
    assert "price" not in body
    assert "stop_price" not in body
    assert "preset_percent_limit" not in body


def test_order_with_no_price_checks_neither_and_places_a_market_order(
    client: Client, http: HttpMock
):
    body = placed(client, http, "order", limit_price=None, stop_price=None)

    assert kind(body) == ("limit", "immediate")
    assert body["price"] == "0.3813"


@pytest.mark.parametrize(("name", "extra"), STOP_LOSS_BUYS, ids=ids(STOP_LOSS_BUYS))
def test_a_stop_loss_buy_is_a_market_stop_priced_at_the_stop(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("market", "stop")
    assert (body["price"], body["stop_price"]) == ("0.4", "0.4")
    assert "preset_percent_limit" not in body


@pytest.mark.parametrize(("name", "extra"), STOP_LIMITS, ids=ids(STOP_LIMITS))
def test_a_stop_limit_is_a_limit_triggered_by_the_stop(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("limit", "stop")
    assert (body["price"], body["stop_price"]) == (extra["limit_price"], extra["stop_price"])
    assert "preset_percent_limit" not in body


@pytest.mark.parametrize("session", SESSIONS)
@pytest.mark.parametrize(("name", "extra"), LIMITS, ids=ids(LIMITS))
def test_a_limit_order_in_any_session_is_an_immediate_limit_with_no_collar(
    client: Client, http: HttpMock, name: str, extra: dict[str, object], session: str
):
    body = placed(client, http, name, market_hours=session, **extra)

    assert kind(body) == ("limit", "immediate")
    assert (body["price"], body["stop_price"]) == ("0.3800", None)
    assert (body["quantity"], body["market_hours"]) == ("10", session)
    assert body["extended_hours"] is (session != "regular_hours")
    assert "preset_percent_limit" not in body


@pytest.mark.parametrize(("name", "extra"), MARKET_SELLS, ids=ids(MARKET_SELLS))
def test_a_market_sell_is_an_immediate_market_order_with_no_price(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("market", "immediate")
    assert "price" not in body
    assert "stop_price" not in body
    assert "preset_percent_limit" not in body


@pytest.mark.parametrize(("name", "extra"), STOP_LOSS_SELLS, ids=ids(STOP_LOSS_SELLS))
def test_a_stop_loss_sell_is_a_market_stop_with_no_price(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert kind(body) == ("market", "stop")
    assert body["stop_price"] == "0.37"
    assert "price" not in body
    assert "preset_percent_limit" not in body


SELLS = [*MARKET_SELLS, *STOP_LOSS_SELLS, *LIMITS[1::2], *STOP_LIMITS[1::2], *TRAILING_SELLS]


@pytest.mark.parametrize(("name", "extra"), SELLS, ids=ids(SELLS))
def test_no_sell_carries_the_collar(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, **extra)

    assert body["side"] == "sell"
    assert "preset_percent_limit" not in body


GTC_KINDS: list[Case] = [
    *LIMITS,
    *STOP_LOSS_BUYS,
    *STOP_LOSS_SELLS,
    *STOP_LIMITS,
    *TRAILING_BUYS,
    *TRAILING_SELLS,
]
# Every kind on every method that places it; MARKET_SELLS' order case passes "gfd" itself.
DEFAULT_KINDS: list[Case] = [
    *MARKET_BUYS,
    *DOLLAR_BUYS,
    *MARKET_SELLS[:3],
    ("order", {"side": "sell"}),
    *GTC_KINDS,
]


@pytest.mark.parametrize(("name", "extra"), DEFAULT_KINDS, ids=ids(DEFAULT_KINDS))
def test_every_kind_left_to_its_default_is_sent_gfd(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    assert placed(client, http, name, **extra)["time_in_force"] == "gfd"


def test_the_default_cases_name_every_method():
    assert {name for name, _ in DEFAULT_KINDS} == {name for name, _, _ in CALLS}


@pytest.mark.parametrize(("name", "extra"), GTC_KINDS, ids=ids(GTC_KINDS))
def test_gtc_is_accepted_and_sent_on_every_kind_but_a_market_order(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    assert placed(client, http, name, time_in_force="gtc", **extra)["time_in_force"] == "gtc"


@pytest.mark.parametrize(("name", "extra"), TRAILING_SELLS, ids=ids(TRAILING_SELLS))
def test_a_trailing_sell_sends_its_stop_and_the_percentage_peg_as_written(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, quantity=100, trail_amount="50", **extra)

    assert kind(body) == ("market", "stop")
    assert body["stop_price"] == "0.1906"
    assert body["trailing_peg"] == {"type": "percentage", "percentage": "50"}
    assert "price" not in body
    for field in QUOTE_FIELDS:
        assert field not in body


@pytest.mark.parametrize(
    ("name", "extra"), [*TRAILING_SELLS, *TRAILING_BUYS], ids=ids([*TRAILING_SELLS, *TRAILING_BUYS])
)
def test_an_amount_trail_is_sent_as_a_price_peg_as_written(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    body = placed(client, http, name, trail_amount="0.0500", trail_type="amount", **extra)

    assert body["trailing_peg"] == {
        "type": "price",
        "price": {"amount": "0.0500", "currency_code": "USD"},
    }
    if body["side"] == "buy":
        # 0.3811 + 0.05 = 0.4311; times 1.05 is 0.452655, rounded up.
        assert (body["stop_price"], body["price"]) == ("0.4311", "0.4527")
    else:
        assert body["stop_price"] == "0.3311"


@pytest.mark.parametrize(("name", "extra"), TRAILING_SELLS, ids=ids(TRAILING_SELLS))
@pytest.mark.parametrize(
    ("trail", "trail_type"),
    [("100", "percentage"), ("150", "percentage"), ("0.3811", "amount"), ("1", "amount")],
)
def test_a_trailing_sell_whose_stop_would_reach_zero_is_refused_after_the_quote(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    extra: dict[str, object],
    trail: str,
    trail_type: str,
):
    answer_placement(http)

    with pytest.raises(ValueError, match=r"^trail_amount") as raised:
        getattr(client, name)(**arguments(name, trail_amount=trail, trail_type=trail_type, **extra))

    assert str(raised.value) == (
        f"trail_amount is {trail}, but the stop price would be at or below zero"
    )
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


@pytest.mark.parametrize(
    ("name", "extra"), [*TRAILING_SELLS, *TRAILING_BUYS], ids=ids([*TRAILING_SELLS, *TRAILING_BUYS])
)
@pytest.mark.parametrize("last", ["0.00", "-1"])
def test_a_trailing_order_from_a_last_trade_price_not_above_zero_raises_the_absent_price_error(
    client: Client, http: HttpMock, name: str, extra: dict[str, object], last: str
):
    answer_placement(http, last=last)

    with pytest.raises(IncompleteResponseError) as raised:
        getattr(client, name)(**arguments(name, trail_amount="5.00", trail_type="amount", **extra))

    assert (raised.value.field, raised.value.subject) == ("last_trade_price", SYMBOL)
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


# A trail under one increment: the stop is rounded toward the market onto or past the last price.
ROUNDED_ONTO_THE_LAST: list[tuple[str, dict[str, object], str, str, str, str, str]] = [
    # 8.00 less 0.1% is 7.992, rounded up.
    ("order_sell_trailing_stop", {}, "8.00", "0.1", "percentage", "8.00", "below"),
    ("order_trailing_stop", {"side": "sell"}, "8.00", "0.1", "percentage", "8.00", "below"),
    # 100.00 less 0.004 is 99.996, rounded up.
    ("order_sell_trailing_stop", {}, "100.00", "0.004", "amount", "100.00", "below"),
    # 10.005 plus 0.001 is 10.006, rounded down, below the last price.
    ("order_buy_trailing_stop", {}, "10.005", "0.001", "amount", "10.00", "above"),
    ("order_trailing_stop", {"side": "buy"}, "10.005", "0.001", "amount", "10.00", "above"),
]


@pytest.mark.parametrize(
    ("name", "extra", "last", "trail", "trail_type", "stop", "side"),
    ROUNDED_ONTO_THE_LAST,
    ids=[f"{case[0]}-{case[2]}-{case[3]}" for case in ROUNDED_ONTO_THE_LAST],
)
def test_a_rounded_stop_not_beyond_the_last_price_on_its_side_is_refused_with_no_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    extra: dict[str, object],
    last: str,
    trail: str,
    trail_type: str,
    stop: str,
    side: str,
):
    answer_placement(http, last=last)

    with pytest.raises(ValueError, match=r"^trail_amount") as raised:
        getattr(client, name)(**arguments(name, trail_amount=trail, trail_type=trail_type, **extra))

    assert str(raised.value) == (
        f"trail_amount is {trail}, but the stop price rounded to its increment, {stop}, would "
        f"not be {side} the last trade price, {last}"
    )
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_each_method_returns_the_stock_order_robinhood_answered(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http)
    name, positional, keywords = call

    order = getattr(client, name)(*positional, **keywords)

    assert isinstance(order, StockOrder)
    assert order.raw == order_answer()
    assert order.id == order_answer()["id"]


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_each_method_raises_on_a_logged_out_client_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, call: Call
):
    name, positional, keywords = call

    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)(*positional, **keywords)

    assert http.calls == []


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_an_unknown_symbol_raises_naming_it_with_no_post(
    client: Client, http: HttpMock, call: Call
):
    answer_listing(http)
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=page())
    name, positional, keywords = call

    with pytest.raises(UnknownSymbolError) as raised:
        getattr(client, name)(*positional, **keywords)

    assert raised.value.symbol == SYMBOL
    assert requests(http) == [LISTING_REQUEST, instrument_request()]
    assert posts(http) == []
