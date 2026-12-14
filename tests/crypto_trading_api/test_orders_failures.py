"""Failures of the order calls on both clients.

Each case runs over the order list (with and without a filter), the open orders, one order,
a cancel and cancel-all: no keys, a 401, the request path's other failures, a field the model
can't read, and a logged-in client whose session the calls never use. Each failure is the order
request's, after the requests the call sends before it (the account read, and for the cancel
the order read too) were answered; ``test_orders_account.py`` covers a failing account read,
and ``test_orders_read_cancel.py`` a failing order read before a cancel.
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
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_URL,
    ORDER_ID,
    ORDERS_URL,
    keyed,
    on_account,
    order,
    page,
    serve_account,
)
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RecordingHook

pytestmark = pytest.mark.unit

REFUSED_TEXT = "An API credential matching the passed in api key was not found."
SERVER_ERROR = {"type": "server_error", "errors": [{"attr": None, "detail": "synthetic"}]}
CANCEL_URL = f"{ORDERS_URL}{ORDER_ID}/cancel/"


def serve_cancel_reads(http: HttpMock) -> None:
    """Serve the account read and the order read a cancel sends before its POST."""
    serve_account(http)
    http.get(f"{ORDERS_URL}{ORDER_ID}/", json=order())


@dataclass(frozen=True)
class Call:
    """One order call: how to call it, its failing request, an answer it reads, and one it can't.

    ``before`` serves the requests the call sends before the failing one, ``sent_before`` of
    them.
    """

    call: Callable[[Client], object]
    method: str
    url: str
    answer: object
    unreadable: object
    field: str
    reads_json: bool = True
    before: Callable[[HttpMock], None] = serve_account
    sent_before: int = 1


CALLS = {
    "list": Call(
        lambda c: c.get_all_crypto_api_orders(),
        "GET",
        ORDERS_URL,
        page([]),
        page([order(average_price="synthetic")]),
        "CryptoApiOrder.average_price",
    ),
    "list-filtered": Call(
        lambda c: c.get_all_crypto_api_orders(state="open"),
        "GET",
        ORDERS_URL,
        page([]),
        page([order(created_at="synthetic")]),
        "CryptoApiOrder.created_at",
    ),
    "open": Call(
        lambda c: c.get_all_open_crypto_api_orders(),
        "GET",
        ORDERS_URL,
        page([]),
        page([order(executions=[{"quantity": "synthetic"}])]),
        "CryptoApiOrder.executions[0].quantity",
    ),
    "one": Call(
        lambda c: c.get_crypto_api_order_info(ORDER_ID),
        "GET",
        f"{ORDERS_URL}{ORDER_ID}/",
        order(),
        order(limit_order_config={"limit_price": "synthetic"}),
        "CryptoApiOrder.limit_order_config.limit_price",
    ),
    "cancel": Call(
        lambda c: c.cancel_crypto_api_order(ORDER_ID),
        "POST",
        CANCEL_URL,
        {},
        order(filled_asset_quantity="synthetic"),
        "CryptoApiOrder.filled_asset_quantity",
        reads_json=False,
        before=serve_cancel_reads,
        sent_before=2,
    ),
}
CALL_PARAMS = [pytest.param(call, id=name) for name, call in CALLS.items()]


def cancel_all(client: Client) -> object:
    return client.cancel_all_crypto_api_orders()


def serve(http: HttpMock, call: Call, **reply: Any) -> None:
    call.before(http)
    http.add(call.method, call.url, **reply)


@pytest.mark.parametrize(
    "call",
    [
        *CALL_PARAMS,
        pytest.param(Call(cancel_all, "GET", ORDERS_URL, page([]), page([]), ""), id="cancel-all"),
    ],
)
def test_no_keys_raise_and_send_nothing(client: Client, http: HttpMock, call: Call):
    with pytest.raises(CryptoApiKeysMissingError):
        call.call(client)

    assert http.calls == []


@pytest.mark.parametrize(
    "body", [{"body": REFUSED_TEXT}, {"json": {"type": "client_error", "errors": []}}]
)
@pytest.mark.parametrize("call", CALL_PARAMS)
def test_a_401_raises_the_keys_refused_error(
    client: Client, http: HttpMock, call: Call, body: dict[str, Any]
):
    serve(http, call, status=401, **body)

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        call.call(keyed(client))

    assert raised.value.status == 401
    assert raised.value.body is not None
    assert len(http.calls) == call.sent_before + 1


def test_a_401_on_cancel_alls_read_stops_it(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, status=401, body=REFUSED_TEXT)

    with pytest.raises(CryptoApiKeysRefusedError):
        keyed(client).cancel_all_crypto_api_orders()

    assert len(http.calls) == 2


def test_a_401_on_a_cancel_alls_cancel_stops_it_with_a_note(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, json=page([order(id=i) for i in "ABCD"]))
    http.post(f"{ORDERS_URL}A/cancel/", body="")
    http.post(f"{ORDERS_URL}B/cancel/", status=500, json=SERVER_ERROR)
    http.post(f"{ORDERS_URL}C/cancel/", status=401, body=REFUSED_TEXT)

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert type(raised.value) is CryptoApiKeysRefusedError
    assert (raised.value.status, raised.value.body) == (401, REFUSED_TEXT)
    assert raised.value.__notes__ == [
        "Cancel-all stopped when an order's cancel was answered 401, taken as Robinhood"
        " refusing the keys or the signature, so the cancels left weren't sent."
        " Cancelled: 1. Failed: 1. Not attempted: 1."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    ]
    assert [str(call.request.url) for call in http.calls] == [
        ACCOUNT_URL,
        on_account(ORDERS_URL),
        *(f"{ORDERS_URL}{i}/cancel/" for i in "ABC"),
    ]


OTHER_FAILURES = {
    "timeout": ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
    "transport": ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    "500": ({"status": 500, "json": SERVER_ERROR}, RequestRefusedError),
    "403": ({"status": 403, "json": SERVER_ERROR}, RequestRefusedError),
    "not-json": ({"body": "not json"}, UnexpectedResponseError),
}
# The cancel takes a 2xx text/plain answer that isn't JSON, such as the not-json case's, as
# success, so it has no not-json case; its other non-JSON answers are in
# test_orders_read_cancel.py.
FAILING_CALLS = [
    pytest.param(call, failure, id=f"{name}-{failure_name}")
    for name, call in CALLS.items()
    for failure_name, failure in OTHER_FAILURES.items()
    if call.reads_json or failure_name != "not-json"
]


@pytest.mark.parametrize(("call", "failure"), FAILING_CALLS)
def test_other_failures_raise_as_the_request_path_raises_them(
    client: Client, http: HttpMock, call: Call, failure: tuple[dict[str, Any], type[Exception]]
):
    reply, raised = failure
    serve(http, call, **reply)

    with pytest.raises(raised) as excinfo:
        call.call(keyed(client))

    assert type(excinfo.value) is raised
    if "status" in reply:
        assert getattr(excinfo.value, "status", None) == reply["status"]
        assert getattr(excinfo.value, "body", None) == SERVER_ERROR
    assert len(http.calls) == call.sent_before + 1


# A cancel's unreadable answer is wrapped, as the cancel may have been accepted; its own
# case is in test_orders_read_cancel.py.
@pytest.mark.parametrize("call", [param for param in CALL_PARAMS if param.id != "cancel"])
def test_an_unreadable_field_names_the_model_and_field(client: Client, http: HttpMock, call: Call):
    serve(http, call, json=call.unreadable)

    with pytest.raises(UnreadableFieldError) as raised:
        call.call(keyed(client))

    assert str(raised.value).startswith(f"{call.field}: expected")
    assert "synthetic" not in str(raised.value)


@pytest.mark.parametrize("status", [200, 401])
@pytest.mark.parametrize("call", CALL_PARAMS)
def test_a_logged_in_client_sends_no_session_authorization_login_or_refresh(
    client: Client, harness_run: HarnessRun, http: HttpMock, call: Call, status: int
):
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)
    assert harness_run.client._state.logged_in
    if status == 200:
        serve(http, call, json=call.answer)
    else:
        serve(http, call, status=401, body=REFUSED_TEXT)

    try:
        call.call(keyed(client))
    except CryptoApiKeysRefusedError:
        assert status == 401

    assert len(http.calls) == call.sent_before + 1
    for sent in http.calls:
        assert sent.request.url.host == "trading.robinhood.com"
        assert "Authorization" not in sent.request.headers
        assert SYNTHETIC_AUTHORIZATION not in str(sent.request.headers)
    assert hook.records == []
