"""Shared fixtures of the official-API order tests and the holdings read's tests: synthetic
shapes and request checks.

Holds no test. The pair is ``DOGE-USD``, whose ``quote_increment`` of ``0.000001`` allows a
sub-$1 price and whose ``asset_increment`` is ``1``. Every id is a made-up UUID and no
account number is real. Numbers Robinhood gives as JSON numbers are written here from Python
floats, so they keep at most 15 significant digits.

The account, order and holdings paths are literals, not the library's constants: the account is
read on v1; an order is placed on v1, and read, listed and cancelled on v2; the holdings are read
on v2. Each v2 read sends the account number the account read gives.
"""

import json
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._crypto_trading_api import order_placement
from greenrobin_stocks._crypto_trading_api.reads import TRADING_PAIRS_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.request.support import TOO_DEEP

SYMBOL = "DOGE-USD"
PAIRS_URL = OFFICIAL_HOST + TRADING_PAIRS_PATH
PAIR_READ_PATH = f"{TRADING_PAIRS_PATH}?symbol={SYMBOL}"
PLACEMENT_PATH = "/api/v1/crypto/trading/orders/"
PLACEMENT_URL = OFFICIAL_HOST + PLACEMENT_PATH
ORDERS = "/api/v2/crypto/trading/orders/"
ORDERS_URL = OFFICIAL_HOST + ORDERS
HOLDINGS = "/api/v2/crypto/trading/holdings/"
ACCOUNT = "/api/v1/crypto/trading/accounts/"
ACCOUNT_URL = OFFICIAL_HOST + ACCOUNT
CLIENT_ORDER_ID = "aaaaaaaa-0000-4000-8000-000000000001"
ORDER_ID = "bbbbbbbb-0000-4000-8000-000000000001"
ACCOUNT_NUMBER = "synthetic-account-0001"
# The query each v2 read carries, and the account read each such call sends first.
ON_ACCOUNT = {"account_number": ACCOUNT_NUMBER}
ACCOUNT_READ = ("GET", ACCOUNT)
# 2xx cancel answers that are neither JSON nor text/plain, as a gateway or proxy might send
# them: (Content-Type, body).
NOT_TEXT = [
    pytest.param("text/html", "<html><body>Maintenance</body></html>", id="html"),
    pytest.param("application/json", '{"detail": ', id="truncated-json"),
    pytest.param("application/json", TOO_DEEP, id="nested-too-deep"),
    pytest.param("application/octet-stream", "synthetic", id="octet-stream"),
    pytest.param("", "synthetic", id="empty-content-type"),
]


# Written out, not imported from the library, so a change to its text fails the tests using it.
def placed_outcome(client_order_id: str = CLIENT_ORDER_ID) -> str:
    """The clause ending a placement failure's message when the order may have been placed."""
    return (
        "the order may have been placed, so look for its client_order_id in "
        "get_all_crypto_api_orders() before placing it again; its client_order_id is "
        f"{client_order_id}"
    )


def placed_note(client_order_id: str = CLIENT_ORDER_ID) -> str:
    """``placed_outcome`` as a placement failure's note: capitalised, with a full stop."""
    outcome = placed_outcome(client_order_id)
    return f"{outcome[:1].upper()}{outcome[1:]}."


ENDED_STATES = ["canceled", "filled", "failed"]
# Fields the order model can't read: a malformed decimal and a malformed timestamp.
UNREADABLE_FIELDS = [
    pytest.param({"average_price": "synthetic"}, id="decimal"),
    pytest.param({"created_at": "synthetic"}, id="timestamp"),
]


def account(**fields: Any) -> dict[str, Any]:
    """The synthetic v1 crypto account the keys belong to; ``fields`` replace keys."""
    answer = {
        "account_number": ACCOUNT_NUMBER,
        "status": "active",
        "buying_power": "100.00",
        "buying_power_currency": "USD",
    }
    answer.update(fields)
    return answer


def serve_account(http: HttpMock, **reply: Any) -> None:
    """Answer the account read with ``account()``, or with ``reply``'s keywords when given."""
    http.get(ACCOUNT_URL, **(reply or {"json": account()}))


def on_account(path: str) -> str:
    """``path`` with the account number's query, as a v2 read sends it."""
    return f"{path}?account_number={ACCOUNT_NUMBER}"


def doge_pair(**fields: Any) -> dict[str, Any]:
    """The v1 ``DOGE-USD`` pair, its increments as decimal strings; ``fields`` replace keys."""
    pair = {
        "symbol": SYMBOL,
        "asset_code": "DOGE",
        "quote_code": "USD",
        "quote_increment": "0.000001",
        "asset_increment": "1",
        "min_order_size": "1",
        "max_order_size": "1000000",
        "status": "tradable",
    }
    pair.update(fields)
    return pair


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    """One page of ``results``."""
    return {"next": next_link, "previous": None, "results": results}


def order(**fields: Any) -> dict[str, Any]:
    """A synthetic order, open, with one fill; ``fields`` replace keys."""
    answer = {
        "id": ORDER_ID,
        "account_number": ACCOUNT_NUMBER,
        "symbol": SYMBOL,
        "client_order_id": CLIENT_ORDER_ID,
        "side": "buy",
        "type": "limit",
        "state": "open",
        "average_price": 0.1234,
        "filled_asset_quantity": 25.0,
        "created_at": "2026-11-19T01:02:03.456789-04:00",
        "updated_at": "2026-11-19T01:02:04Z",
        "executions": [
            {
                "effective_price": "0.123400",
                "quantity": "25.00",
                "timestamp": "2026-11-19T01:02:04Z",
            }
        ],
        "limit_order_config": {"asset_quantity": "100", "limit_price": "0.123400"},
    }
    answer.update(fields)
    return answer


def without(item: dict[str, Any], key: str) -> dict[str, Any]:
    """``item`` without ``key``."""
    return {k: v for k, v in item.items() if k != key}


# Raw orders cancel-all and the open orders take as open, each unreadable, with the field its
# error names: a state outside the ended ones, no state, a state that isn't text, and an item
# that isn't an object.
UNREADABLE_OPEN = [
    pytest.param(
        order(state="open", average_price="synthetic"), "CryptoApiOrder.average_price", id="open"
    ),
    pytest.param(
        order(state="partially_filled", created_at="synthetic"),
        "CryptoApiOrder.created_at",
        id="partially-filled",
    ),
    pytest.param(
        order(state="pending", average_price="synthetic"),
        "CryptoApiOrder.average_price",
        id="unlisted-state",
    ),
    pytest.param(
        without(order(created_at="synthetic"), "state"), "CryptoApiOrder.created_at", id="no-state"
    ),
    pytest.param(order(state=5), "CryptoApiOrder.state", id="state-a-number"),
    pytest.param(order(state=["filled"]), "CryptoApiOrder.state", id="state-a-list"),
    pytest.param(["filled"], "CryptoApiOrder", id="not-an-object"),
]


def serve_pair(http: HttpMock, **fields: Any) -> None:
    """Answer the pair read of ``DOGE-USD`` with its pair, ``fields`` replacing keys."""
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, json=page([doge_pair(**fields)]))


def keyed(client: Client) -> Client:
    """``client``, given the fake keys."""
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def fix_client_order_id(monkeypatch: pytest.MonkeyPatch, value: str = CLIENT_ORDER_ID) -> None:
    """Make every placement's client order id ``value``."""
    monkeypatch.setattr(order_placement, "new_client_order_id", lambda: value)


def compact(body: object) -> bytes:
    """``body`` as the compact JSON bytes a request carries."""
    return json.dumps(body, separators=(",", ":")).encode()


def raw_path(request: httpx2.Request) -> str:
    """The request's path and query, as sent."""
    return request.url.raw_path.decode("ascii")


def assert_signed_request(request: httpx2.Request, now: float) -> None:
    """``request`` went to the official host, signed with the fake keys at ``now``."""
    assert request.url.host == "trading.robinhood.com"
    assert "Authorization" not in request.headers
    assert_signed(request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=now)


def methods_sent(http: HttpMock) -> list[tuple[str, str]]:
    """Each request the mock received, as its method and path with query, in order."""
    return [(call.request.method, raw_path(call.request)) for call in http.calls]
