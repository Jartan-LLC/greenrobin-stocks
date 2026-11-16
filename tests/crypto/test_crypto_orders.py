"""The POST each crypto order and cancel function sends: method, URL and body, as they are today.

The bodies were recorded from the code against the fakes in ``tests/conftest.py``.
``ref_id`` (a fresh UUID) and ``bid_ask_timestamp`` (the current time) differ on every
call, so they are checked by format and compared as placeholders.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import (
    NUMMUS,
    UUID,
    posts,
)

pytestmark = pytest.mark.unit

REF_ID = "<ref_id>"
TIMESTAMP = "<timestamp>"
TIMESTAMP_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")
ORDER_REPLY = {"id": "77777777-7777-4777-8777-777777777777", "state": "queued"}

CALLS: dict[str, Callable[[], Any]] = {
    "order_buy_crypto_by_price": lambda: rh.order_buy_crypto_by_price("btc", 100),
    "order_sell_crypto_by_price": lambda: rh.order_sell_crypto_by_price("btc", 100),
    "order_buy_crypto_by_quantity": lambda: rh.order_buy_crypto_by_quantity("btc", 0.01),
    "order_sell_crypto_by_quantity": lambda: rh.order_sell_crypto_by_quantity("btc", 0.01),
    "order_buy_crypto_limit": lambda: rh.order_buy_crypto_limit("btc", 0.01, 59000),
    "order_sell_crypto_limit": lambda: rh.order_sell_crypto_limit("btc", 0.01, 61000),
    "order_buy_crypto_limit_by_price": lambda: rh.order_buy_crypto_limit_by_price(
        "btc", 100, 50000
    ),
    "order_sell_crypto_limit_by_price": lambda: rh.order_sell_crypto_limit_by_price(
        "btc", 100, 50000
    ),
    "order_crypto": lambda: rh.order_crypto("btc", "buy", 0.01),
}

EXPECTED = {
    "order_buy_crypto_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.001667,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_sell_crypto_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59999.87,
            "quantity": 0.001667,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_buy_crypto_by_quantity": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_sell_crypto_by_quantity": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59999.87,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_buy_crypto_limit": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59000,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_sell_crypto_limit": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 61000,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_buy_crypto_limit_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 50000,
            "quantity": 0.002,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_sell_crypto_limit_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 50000,
            "quantity": 0.002,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_crypto": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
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
        (lambda: rh.cancel_crypto_order("ORDER1"), f"{NUMMUS}/orders/ORDER1/cancel/"),
    ],
    ids=["cancel_crypto_order"],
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
        (rh.cancel_all_crypto_orders, f"{NUMMUS}/orders/", "cancel_url"),
    ],
    ids=["cancel_all_crypto_orders"],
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


# A failed request raises these exceptions today; #6 changes how a failed request reports.


@pytest.mark.parametrize(
    ("call", "list_url"),
    [
        (rh.get_all_open_crypto_orders, f"{NUMMUS}/orders/"),
        (rh.cancel_all_crypto_orders, f"{NUMMUS}/orders/"),
    ],
    ids=[
        "get_all_open_crypto_orders",
        "cancel_all_crypto_orders",
    ],
)
def test_open_orders_raise_type_error_when_the_orders_request_fails(
    call: Callable[[], Any], list_url: str, http: responses.RequestsMock, logged_in: None
):
    http.get(list_url, status=500)

    with pytest.raises(TypeError):
        call()
