"""Failures of every read on both clients.

Each case runs over every read: no keys, a 401, the request path's other failures, a
field the model can't read, and a logged-in client whose session the reads never use. The
holdings read sends the account read first; here that read is answered, and each failure comes
from the holdings request. ``test_orders_account.py`` covers a failing account read.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto_trading_api import reads
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import HOLDINGS, serve_account
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RecordingHook

pytestmark = pytest.mark.unit

REFUSED_TEXT = "An API credential matching the passed in api key was not found."
SERVER_ERROR = {"type": "server_error", "errors": [{"attr": None, "detail": "synthetic"}]}


@dataclass(frozen=True)
class Read:
    """One public read: how to call it, its URL, an answer it reads, and one it can't.

    ``before`` serves the requests the read sends before the failing one, ``sent_before`` of
    them.
    """

    call: Callable[[Client], object]
    url: str
    answer: dict[str, Any]
    unreadable: dict[str, Any]
    field: str
    before: Callable[[HttpMock], None] | None = None
    sent_before: int = 0


def results(*items: dict[str, Any]) -> dict[str, Any]:
    return {"next": None, "previous": None, "results": list(items)}


READS = {
    "account": Read(
        lambda c: c.get_crypto_api_account(),
        OFFICIAL_HOST + reads.ACCOUNT_PATH,
        {"status": "active"},
        {"buying_power": "synthetic"},
        "CryptoApiAccount.buying_power",
    ),
    "trading_pairs": Read(
        lambda c: c.get_crypto_api_trading_pairs(),
        OFFICIAL_HOST + reads.TRADING_PAIRS_PATH,
        results(),
        results({"symbol": "BTC-USD", "min_order_size": "synthetic"}),
        "CryptoApiTradingPair.min_order_size",
    ),
    "trading_pairs_by_symbols": Read(
        lambda c: c.get_crypto_api_trading_pairs_by_symbols("BTC-USD"),
        OFFICIAL_HOST + reads.TRADING_PAIRS_PATH,
        results(),
        results({"symbol": "BTC-USD", "status": 5}),
        "CryptoApiTradingPair.status",
    ),
    "holdings": Read(
        lambda c: c.get_crypto_api_holdings(),
        OFFICIAL_HOST + HOLDINGS,
        results(),
        results({"asset_code": "BTC", "total_quantity": "synthetic"}),
        "CryptoApiHolding.total_quantity",
        before=serve_account,
        sent_before=1,
    ),
    "best_bid_ask": Read(
        lambda c: c.get_crypto_api_best_bid_ask("BTC-USD"),
        OFFICIAL_HOST + reads.BEST_BID_ASK_PATH,
        results(),
        results({"symbol": "BTC-USD", "price": "synthetic"}),
        "CryptoApiBidAsk.price",
    ),
    "estimated_price": Read(
        lambda c: c.get_crypto_api_estimated_price("BTC-USD", "1", "ask"),
        OFFICIAL_HOST + reads.ESTIMATED_PRICE_PATH,
        results({"symbol": "BTC-USD", "side": "ask", "quantity": "1"}),
        results({"symbol": "BTC-USD", "side": "ask", "quantity": "1", "price": "synthetic"}),
        "CryptoApiEstimatedPrice.price",
    ),
}
READ_PARAMS = [pytest.param(read, id=name) for name, read in READS.items()]


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def serve(http: HttpMock, read: Read, **reply: Any) -> None:
    if read.before is not None:
        read.before(http)
    http.get(read.url, **reply)


@pytest.mark.parametrize("read", READ_PARAMS)
def test_no_keys_raise_and_send_nothing(client: Client, http: HttpMock, read: Read):
    with pytest.raises(CryptoApiKeysMissingError):
        read.call(client)

    assert http.calls == []


@pytest.mark.parametrize("body", ["text", "json"])
@pytest.mark.parametrize("read", READ_PARAMS)
def test_a_401_raises_the_keys_refused_error_with_status_and_body(
    client: Client, http: HttpMock, read: Read, body: str
):
    if body == "text":
        serve(http, read, status=401, body=REFUSED_TEXT)
    else:
        serve(http, read, status=401, json={"type": "client_error", "errors": []})

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        read.call(keyed(client))

    assert raised.value.status == 401
    assert raised.value.body is not None
    assert len(http.calls) == 1 + read.sent_before


@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
        ({"status": 500, "json": SERVER_ERROR}, RequestRefusedError),
        ({"status": 403, "json": SERVER_ERROR}, RequestRefusedError),
        ({"body": "not json"}, UnexpectedResponseError),
    ],
    ids=["timeout", "transport", "500", "403", "not-json"],
)
@pytest.mark.parametrize("read", READ_PARAMS)
def test_other_failures_raise_as_the_request_path_raises_them(
    client: Client, http: HttpMock, read: Read, reply: dict[str, Any], raised: type[Exception]
):
    serve(http, read, **reply)

    with pytest.raises(raised) as excinfo:
        read.call(keyed(client))

    assert type(excinfo.value) is raised
    if "status" in reply:
        assert getattr(excinfo.value, "status", None) == reply["status"]
        assert getattr(excinfo.value, "body", None) == SERVER_ERROR


@pytest.mark.parametrize("read", READ_PARAMS)
def test_an_unreadable_field_names_the_model_and_field_and_holds_no_value(
    client: Client, http: HttpMock, read: Read
):
    serve(http, read, json=read.unreadable)

    with pytest.raises(UnreadableFieldError) as raised:
        read.call(keyed(client))

    assert str(raised.value).startswith(f"{read.field}: expected")
    assert "synthetic" not in str(raised.value)


@pytest.mark.parametrize("status", [200, 401])
@pytest.mark.parametrize("read", READ_PARAMS)
def test_a_logged_in_client_sends_no_session_authorization_login_or_refresh(
    client: Client, harness_run: HarnessRun, http: HttpMock, read: Read, status: int
):
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)
    assert harness_run.client._state.logged_in
    if status == 200:
        serve(http, read, json=read.answer)
    else:
        serve(http, read, status=401, body=REFUSED_TEXT)

    try:
        read.call(keyed(client))
    except CryptoApiKeysRefusedError:
        assert status == 401

    assert len(http.calls) == 1 + read.sent_before
    for call in http.calls:
        assert call.request.url.host == "trading.robinhood.com"
        assert "Authorization" not in call.request.headers
        assert SYNTHETIC_AUTHORIZATION not in str(call.request.headers)
    assert hook.records == []
