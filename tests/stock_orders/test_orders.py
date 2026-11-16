"""The POST each order and cancel function sends: method, URL and body, as they are today.

The bodies were recorded from the code against the fakes in ``tests/conftest.py``.
``ref_id`` (a fresh UUID) and ``bid_ask_timestamp`` (the current time) differ on every
call, so they are checked by format and compared as placeholders.
"""

import logging
import re
from collections.abc import Callable
from typing import Any

import pytest
import responses
from responses import matchers

import greenrobin_stocks as rh
from greenrobin_stocks import orders
from tests.conftest import (
    ACCOUNT_URL,
    API,
    INSTRUMENT_URL,
    QUOTE,
    SYMBOL,
    UUID,
    posts,
)

pytestmark = pytest.mark.unit

REF_ID = "<ref_id>"
TIMESTAMP = "<timestamp>"
TIMESTAMP_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")
ORDER_REPLY = {"id": "77777777-7777-4777-8777-777777777777", "state": "queued"}

CALLS: dict[str, Callable[[], Any]] = {
    "order_buy_market": lambda: rh.order_buy_market("aapl", 2),
    "order_sell_market": lambda: rh.order_sell_market("aapl", 2),
    "order_buy_limit": lambda: rh.order_buy_limit("aapl", 2, 140.555),
    "order_sell_limit": lambda: rh.order_sell_limit("aapl", 2, 160.555),
    "order_buy_stop_loss": lambda: rh.order_buy_stop_loss("aapl", 2, 155.555),
    "order_sell_stop_loss": lambda: rh.order_sell_stop_loss("aapl", 2, 145.555),
    "order_buy_stop_limit": lambda: rh.order_buy_stop_limit("aapl", 2, 156.555, 155.555),
    "order_sell_stop_limit": lambda: rh.order_sell_stop_limit("aapl", 2, 144.555, 145.555),
    "order_buy_trailing_stop": lambda: rh.order_buy_trailing_stop("aapl", 2, 5),
    "order_sell_trailing_stop": lambda: rh.order_sell_trailing_stop(
        "aapl", 2, 3, trail_type="amount"
    ),
    "order_buy_fractional_by_quantity": lambda: rh.order_buy_fractional_by_quantity("aapl", 0.5),
    "order_sell_fractional_by_quantity": lambda: rh.order_sell_fractional_by_quantity("aapl", 0.5),
    "order_buy_fractional_by_price": lambda: rh.order_buy_fractional_by_price("aapl", 75),
    "order_sell_fractional_by_price": lambda: rh.order_sell_fractional_by_price("aapl", 75),
    "order": lambda: rh.order("aapl", 3, "buy", market_hours="extended_hours"),
}

EXPECTED = {
    "order_buy_market": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_market": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order_buy_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 140.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": None,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "price": 160.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": None,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_stop_loss": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 155.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 155.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_stop_loss": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 145.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_buy_stop_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 156.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 155.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_stop_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "price": 144.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 145.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_buy_trailing_stop": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "price": 165.38,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 157.5,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trailing_peg": {"percentage": "5.0", "type": "percentage"},
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_sell_trailing_stop": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 147.0,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trailing_peg": {"price": {"amount": 3.0, "currency_code": "USD"}, "type": "price"},
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_buy_fractional_by_quantity": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 0.5,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_fractional_by_quantity": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 0.5,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order_buy_fractional_by_price": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 0.4996,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_fractional_by_price": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 0.5004,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "extended_hours",
            "order_form_version": 4,
            "price": 150.12,
            "quantity": 3,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
}


def normalized(body: dict[str, Any]) -> dict[str, Any]:
    """The body with its per-call values checked and replaced by their placeholders."""
    body = dict(body)
    assert UUID.match(body["ref_id"]), body["ref_id"]
    body["ref_id"] = REF_ID
    if "bid_ask_timestamp" in body:
        assert TIMESTAMP_FORMAT.match(body["bid_ask_timestamp"]), body["bid_ask_timestamp"]
        body["bid_ask_timestamp"] = TIMESTAMP
    return body


def test_every_call_has_an_expected_post():
    assert set(CALLS) == set(EXPECTED)


@pytest.mark.parametrize("name", CALLS)
def test_order_sends_its_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    name: str,
    http: responses.RequestsMock,
    logged_in: None,
    stock_api: None,
    crypto_api: None,
    option_api: None,
):
    url, body = EXPECTED[name]
    http.post(url, json=ORDER_REPLY, status=201)

    result = CALLS[name]()

    assert result == ORDER_REPLY
    [(method, sent_url, sent_body)] = posts(http)
    assert (method, sent_url) == ("POST", url)
    assert normalized(sent_body) == body


@pytest.mark.parametrize(
    ("call", "url"),
    [
        (lambda: rh.cancel_stock_order("ORDER1"), f"{API}/orders/ORDER1/cancel/"),
    ],
    ids=["cancel_stock_order"],
)
def test_cancel_one_order_posts_an_empty_body(
    call: Callable[[], Any], url: str, http: responses.RequestsMock, logged_in: None
):
    http.post(url, json={})

    result = call()

    assert result == {}
    assert posts(http) == [("POST", url, None)]


@pytest.mark.parametrize(
    ("call", "list_url", "cancel_key"),
    [
        (rh.cancel_all_stock_orders, f"{API}/orders/", "cancel"),
    ],
    ids=["cancel_all_stock_orders"],
)
def test_cancel_all_posts_to_each_open_order(
    call: Callable[[], Any],
    list_url: str,
    cancel_key: str,
    http: responses.RequestsMock,
    logged_in: None,
):
    open_order = {"id": "A", cancel_key: f"{list_url}A/cancel/"}
    done_order = {"id": "B", cancel_key: None}
    http.get(list_url, json={"results": [open_order, done_order], "next": None})
    http.post(f"{list_url}A/cancel/", json={})

    result = call()

    assert result == [open_order]
    assert posts(http) == [("POST", f"{list_url}A/cancel/", None)]


@pytest.mark.parametrize(
    ("extended_hours", "stop_price"),
    [(False, 142.5), (True, 143.45)],
    ids=["regular_hours", "extended_hours"],
)
def test_trailing_stop_prices_from_the_extended_hours_trade_only_with_extended_hours(
    extended_hours: bool,
    stop_price: float,
    http: responses.RequestsMock,
    logged_in: None,
    caplog: pytest.LogCaptureFixture,
):
    quote = QUOTE | {
        "last_trade_price": "150.000000",
        "last_extended_hours_trade_price": "151.000000",
    }
    http.get(
        f"{API}/quotes/",
        match=[matchers.query_param_matcher({"symbols": SYMBOL})],
        json={"results": [quote]},
    )
    http.get(
        f"{API}/instruments/",
        match=[matchers.query_param_matcher({"symbol": SYMBOL})],
        json={"results": [{"url": INSTRUMENT_URL}]},
    )
    http.get(
        f"{API}/accounts/",
        match=[matchers.query_param_matcher({"default_to_all_accounts": "true"})],
        json={"results": [{"url": ACCOUNT_URL}]},
    )
    http.post(f"{API}/orders/", json=ORDER_REPLY, status=201)

    rh.order_sell_trailing_stop("aapl", 2, 5, extended_hours=extended_hours)

    [(_, _, body)] = posts(http)
    assert body["stop_price"] == stop_price
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []


# A failed request raises these exceptions today; #6 changes how a failed request reports.


@pytest.mark.parametrize(
    ("call", "list_url"),
    [
        (rh.get_all_open_stock_orders, f"{API}/orders/"),
        (rh.cancel_all_stock_orders, f"{API}/orders/"),
    ],
    ids=[
        "get_all_open_stock_orders",
        "cancel_all_stock_orders",
    ],
)
def test_open_orders_raise_type_error_when_the_orders_request_fails(
    call: Callable[[], Any], list_url: str, http: responses.RequestsMock, logged_in: None
):
    http.get(list_url, status=500)

    with pytest.raises(TypeError):
        call()


def test_find_stock_orders_raises_type_error_when_the_orders_request_fails(
    http: responses.RequestsMock, logged_in: None
):
    http.get(f"{API}/orders/", status=500)

    with pytest.raises(TypeError):
        rh.find_stock_orders(state="filled")


@pytest.mark.parametrize(
    "call",
    [
        lambda: rh.order_buy_market("aapl", 2),
        lambda: rh.order_buy_fractional_by_price("aapl", 75),
        lambda: rh.order_sell_trailing_stop("aapl", 2, 5),
    ],
    ids=["order", "order_buy_fractional_by_price", "order_trailing_stop"],
)
def test_order_raises_type_error_when_the_quote_request_fails(
    call: Callable[[], Any], http: responses.RequestsMock, logged_in: None
):
    http.get(f"{API}/quotes/", status=500)

    with pytest.raises(TypeError):
        call()


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        (0.0012345678, 0.001235),
        (0.01, 0.01),
        ("0.123456", 0.1235),
        (1, 1.0),
        (123.456, 123.46),
    ],
)
def test_round_price(price: float | str, expected: float):
    assert orders.round_price(price) == expected
