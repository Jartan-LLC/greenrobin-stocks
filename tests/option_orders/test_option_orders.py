"""The POST each option order and cancel function sends: method, URL and body, as they are today.

The bodies were recorded from the code against the fakes in ``tests/conftest.py``.
``ref_id`` (a fresh UUID) and ``bid_ask_timestamp`` (the current time) differ on every
call, so they are checked by format and compared as placeholders.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import option_orders
from tests.conftest import (
    ACCOUNT_URL,
    API,
    EXPIRATION,
    OPTION_ID,
    PUT_OPTION_ID,
    UUID,
    HttpMock,
    posts,
)

pytestmark = pytest.mark.unit

REF_ID = "<ref_id>"
TIMESTAMP = "<timestamp>"
TIMESTAMP_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")
ORDER_REPLY = {"id": "77777777-7777-4777-8777-777777777777", "state": "queued"}

SPREAD = [
    {
        "expirationDate": EXPIRATION,
        "strike": "200",
        "optionType": "call",
        "effect": "open",
        "action": "buy",
        "ratio_quantity": 1,
    },
    {
        "expirationDate": EXPIRATION,
        "strike": "200",
        "optionType": "put",
        "effect": "open",
        "action": "sell",
        "ratio_quantity": 1,
    },
]

CALLS: dict[str, Callable[[], Any]] = {
    "order_buy_option_limit": lambda: option_orders.order_buy_option_limit(
        "open",
        "debit",
        1.25,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_sell_option_limit": lambda: option_orders.order_sell_option_limit(
        "close",
        "credit",
        1.75,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_buy_option_stop_limit": lambda: option_orders.order_buy_option_stop_limit(
        "open",
        "debit",
        1.3,
        1.25,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_sell_option_stop_limit": lambda: option_orders.order_sell_option_stop_limit(
        "close",
        "credit",
        1.7,
        1.75,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_option_spread": lambda: option_orders.order_option_spread(
        "debit", 0.5, "aapl", 1, SPREAD
    ),
}

EXPECTED = {
    "order_buy_option_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.25,
            "quantity": 1,
            "ref_id": REF_ID,
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_option_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "credit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "close",
                    "ratio_quantity": 1,
                    "side": "sell",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.75,
            "quantity": 1,
            "ref_id": REF_ID,
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_option_stop_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.3,
            "quantity": 1,
            "ref_id": REF_ID,
            "stop_price": 1.25,
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_option_stop_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "credit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "close",
                    "ratio_quantity": 1,
                    "side": "sell",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.7,
            "quantity": 1,
            "ref_id": REF_ID,
            "stop_price": 1.75,
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_option_spread": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                },
                {
                    "option": "https://api.robinhood.com/options/instruments/66666666-6666-4666-8666-666666666666/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "sell",
                },
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 0.5,
            "quantity": 1,
            "ref_id": REF_ID,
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
    http: HttpMock,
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
        (
            lambda: option_orders.cancel_option_order("ORDER1"),
            f"{API}/options/orders/ORDER1/cancel/",
        ),
    ],
    ids=["cancel_option_order"],
)
def test_cancel_one_order_posts_an_empty_body(
    call: Callable[[], Any], url: str, http: HttpMock, logged_in: None
):
    http.post(url, json={})

    result = call()

    assert result == {}
    assert posts(http) == [("POST", url, None)]


@pytest.mark.parametrize(
    ("call", "list_url", "cancel_key"),
    [
        (option_orders.cancel_all_option_orders, f"{API}/options/orders/", "cancel_url"),
    ],
    ids=["cancel_all_option_orders"],
)
def test_cancel_all_posts_to_each_open_order(
    call: Callable[[], Any],
    list_url: str,
    cancel_key: str,
    http: HttpMock,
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
    ("call", "direction"),
    [
        (lambda: option_orders.order_option_credit_spread(0.5, "aapl", 1, SPREAD), "credit"),
        (lambda: option_orders.order_option_debit_spread(0.5, "aapl", 1, SPREAD), "debit"),
    ],
    ids=["order_option_credit_spread", "order_option_debit_spread"],
)
def test_spread_wrapper_sends_the_spread_post(
    call: Callable[[], Any],
    direction: str,
    http: HttpMock,
    logged_in: None,
    option_api: None,
):
    http.post(f"{API}/options/orders/", json=ORDER_REPLY, status=201)

    call()

    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", f"{API}/options/orders/")
    assert body["account"] == ACCOUNT_URL
    assert body["time_in_force"] == "gtc"
    assert body["direction"] == direction
    assert [leg["option"] for leg in body["legs"]] == [
        f"{API}/options/instruments/{OPTION_ID}/",
        f"{API}/options/instruments/{PUT_OPTION_ID}/",
    ]


# A failed request raises these exceptions today; #6 changes how a failed request reports.


@pytest.mark.parametrize(
    ("call", "list_url"),
    [
        (option_orders.get_all_open_option_orders, f"{API}/options/orders/"),
        (option_orders.cancel_all_option_orders, f"{API}/options/orders/"),
    ],
    ids=[
        "get_all_open_option_orders",
        "cancel_all_option_orders",
    ],
)
def test_open_orders_raise_type_error_when_the_orders_request_fails(
    call: Callable[[], Any], list_url: str, http: HttpMock, logged_in: None
):
    http.get(list_url, status=500)

    with pytest.raises(TypeError):
        call()
