"""Fake Robinhood endpoints for the unit tests, on the root conftest's ``http`` mock.

Each fixture registers one family of read endpoints with fixed, made-up data, so a
test of a function that sends a POST registers only that POST and asserts on it.
"""

import json
import re
from typing import Any
from urllib.parse import parse_qsl

import pytest
import responses
from responses import matchers

from greenrobin_stocks import helper

API = "https://api.robinhood.com"
NUMMUS = "https://nummus.robinhood.com"

SYMBOL = "AAPL"
INSTRUMENT_ID = "11111111-1111-4111-8111-111111111111"
INSTRUMENT_URL = f"{API}/instruments/{INSTRUMENT_ID}/"
CHAIN_ID = "22222222-2222-4222-8222-222222222222"
ACCOUNT_NUMBER = "5QR00000"
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT_NUMBER}/"
QUOTE = {
    "symbol": SYMBOL,
    "ask_price": "150.123456",
    "bid_price": "149.876543",
    "last_trade_price": "150.000000",
    "last_extended_hours_trade_price": None,
}

CRYPTO_SYMBOL = "BTC"
CRYPTO_PAIR_ID = "33333333-3333-4333-8333-333333333333"
CRYPTO_ACCOUNT_ID = "44444444-4444-4444-8444-444444444444"
CRYPTO_QUOTE = {"ask_price": "60000.129", "bid_price": "59999.871", "id": CRYPTO_PAIR_ID}

EXPIRATION = "2026-12-18"
OPTION_ID = "55555555-5555-4555-8555-555555555555"
PUT_OPTION_ID = "66666666-6666-4666-8666-666666666666"

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def sent(call: Any) -> tuple[str, str, Any]:
    """Return a recorded call's method, URL and body (JSON or form, decoded; None if empty).

    The body's type tells the two apart, not its Content-Type header, which the package
    doesn't always match to the body: requests encodes ``json=`` to bytes and a form
    ``data=`` dict to str.
    """
    req = call.request
    body = req.body
    if body is None:
        return req.method, req.url, None
    if isinstance(body, bytes):
        return req.method, req.url, json.loads(body)
    return req.method, req.url, dict(parse_qsl(body))


def posts(http: responses.RequestsMock) -> list[tuple[str, str, Any]]:
    """Every POST the test sent, decoded, in order."""
    return [sent(c) for c in http.calls if c.request.method == "POST"]


@pytest.fixture
def logged_in() -> None:
    """Let ``@login_required`` functions run; the root fixture logs out afterwards."""
    helper.set_login_state(True)


@pytest.fixture
def stock_api(http: responses.RequestsMock) -> None:
    """Quotes, the instrument and the default account for ``SYMBOL``."""
    http.get(
        f"{API}/quotes/",
        match=[matchers.query_param_matcher({"symbols": SYMBOL})],
        json={"results": [QUOTE]},
    )
    http.get(
        f"{API}/instruments/",
        match=[matchers.query_param_matcher({"symbol": SYMBOL})],
        json={
            "results": [
                {
                    "id": INSTRUMENT_ID,
                    "url": INSTRUMENT_URL,
                    "symbol": SYMBOL,
                    "tradable_chain_id": CHAIN_ID,
                }
            ]
        },
    )
    http.get(
        f"{API}/accounts/",
        match=[matchers.query_param_matcher({"default_to_all_accounts": "true"})],
        json={"results": [{"url": ACCOUNT_URL, "account_number": ACCOUNT_NUMBER}]},
    )


@pytest.fixture
def crypto_api(http: responses.RequestsMock) -> None:
    """The BTC currency pair, its quote and the crypto account."""
    http.get(
        f"{NUMMUS}/currency_pairs/",
        json={
            "results": [
                {
                    "id": CRYPTO_PAIR_ID,
                    "asset_currency": {"code": CRYPTO_SYMBOL},
                    "symbol": "BTC-USD",
                }
            ]
        },
    )
    http.get(f"{API}/marketdata/forex/quotes/{CRYPTO_PAIR_ID}/", json=CRYPTO_QUOTE)
    http.get(f"{NUMMUS}/accounts/", json={"results": [{"id": CRYPTO_ACCOUNT_ID}]})


@pytest.fixture
def option_api(http: responses.RequestsMock, stock_api: None) -> None:
    """``SYMBOL``'s chain (through its instrument) and one option instrument per call/put."""
    for option_type, option_id in (("call", OPTION_ID), ("put", PUT_OPTION_ID)):
        http.get(
            f"{API}/options/instruments/",
            match=[
                matchers.query_param_matcher(
                    {
                        "chain_id": CHAIN_ID,
                        "expiration_dates": EXPIRATION,
                        "strike_price": "200",
                        "type": option_type,
                        "state": "active",
                    }
                )
            ],
            json={"results": [{"id": option_id, "expiration_date": EXPIRATION}], "next": None},
        )
