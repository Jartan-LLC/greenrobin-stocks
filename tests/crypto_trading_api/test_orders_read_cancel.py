"""One order read and one cancel (ST-002 AC-002-2 to AC-002-3b, AC-002-4; SD-8) on both clients.

The read is one signed GET and the cancel one signed POST with no body. Only the cancel takes
a 2xx answer that isn't JSON, the v1 API's sentence, as success (R-77); the read still
raises for it.
"""

import re
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiOrder,
    CryptoApiOrderSentError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto_trading_api.test_orders_support import (
    ORDER_ID,
    ORDERS_URL,
    assert_signed_request,
    keyed,
    methods_sent,
    order,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

ORDERS = "/api/v1/crypto/trading/orders/"
ORDER_URL = f"{ORDERS_URL}{ORDER_ID}/"
CANCEL_URL = f"{ORDERS_URL}{ORDER_ID}/cancel/"
NOT_FOUND = {"type": "client_error", "errors": [{"attr": None, "detail": "Not found."}]}
SUBMITTED = f"Cancel request has been submitted for order {ORDER_ID}"


# AC-002-2: one order, one signed GET


def test_one_order_is_one_signed_get(client: Client, harness_run: HarnessRun, http: HttpMock):
    http.get(ORDER_URL, json=order(state="filled"))

    read = keyed(client).get_crypto_api_order_info(ORDER_ID)

    assert isinstance(read, CryptoApiOrder)
    assert (read.id, read.state) == (ORDER_ID, "filled")
    (call,) = http.calls
    assert (call.request.method, call.request.url.raw_path.decode(), call.request.content) == (
        "GET",
        f"{ORDERS}{ORDER_ID}/",
        b"",
    )
    assert_signed_request(call.request, harness_run.clock.now())


# AC-002-2b: an order Robinhood doesn't know


def test_an_unknown_order_raises_refused_with_status_and_body(client: Client, http: HttpMock):
    http.get(ORDER_URL, status=404, json=NOT_FOUND)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_order_info(ORDER_ID)

    assert (raised.value.status, raised.value.body) == (404, NOT_FOUND)


def test_a_text_answer_to_the_read_still_raises(client: Client, http: HttpMock):
    http.get(ORDER_URL, body="synthetic text")

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_order_info(ORDER_ID)


# AC-002-3: the cancel, one signed POST with no body


def test_a_cancel_is_one_signed_post_with_no_body(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(CANCEL_URL, body=SUBMITTED)

    assert keyed(client).cancel_crypto_api_order(ORDER_ID) is None

    (call,) = http.calls
    assert (call.request.method, call.request.url.raw_path.decode(), call.request.content) == (
        "POST",
        f"{ORDERS}{ORDER_ID}/cancel/",
        b"",
    )
    assert_signed_request(call.request, harness_run.clock.now())


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"body": SUBMITTED}, id="text"),
        pytest.param({"body": ""}, id="empty"),
        pytest.param({"json": {}}, id="empty-object"),
        pytest.param({"json": None}, id="null"),
    ],
)
def test_a_cancel_answer_without_an_order_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(CANCEL_URL, **reply)

    assert keyed(client).cancel_crypto_api_order(ORDER_ID) is None


def test_a_cancel_answered_with_an_order_returns_it(client: Client, http: HttpMock):
    http.post(CANCEL_URL, json=order(state="canceled"))

    cancelled = keyed(client).cancel_crypto_api_order(ORDER_ID)

    assert isinstance(cancelled, CryptoApiOrder)
    assert cancelled.state == "canceled"


def test_a_cancel_answered_with_json_that_isnt_an_order_raises(client: Client, http: HttpMock):
    http.post(CANCEL_URL, json=["synthetic"])

    with pytest.raises(UnreadableFieldError, match=r"^CryptoApiOrder: expected a JSON object$"):
        keyed(client).cancel_crypto_api_order(ORDER_ID)


# AC-002-3b: a failed cancel raises its kind and is never resent


@pytest.mark.parametrize(
    ("reply", "kind", "status"),
    [
        pytest.param({"status": 400, "json": NOT_FOUND}, RequestRefusedError, 400, id="400"),
        pytest.param({"status": 404, "json": NOT_FOUND}, RequestRefusedError, 404, id="404"),
        pytest.param({"status": 500, "json": NOT_FOUND}, RequestRefusedError, 500, id="500"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, None, id="timeout"
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, None, id="transport"
        ),
    ],
)
def test_a_cancel_failure_raises_its_kind_after_one_post(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[Exception], status: int | None
):
    http.post(CANCEL_URL, **reply)

    with pytest.raises(kind) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    assert type(raised.value) is kind
    assert not isinstance(raised.value, CryptoApiOrderSentError)
    assert getattr(raised.value, "status", None) == status
    if status is not None:
        assert getattr(raised.value, "body", None) == NOT_FOUND
    assert methods_sent(http) == [("POST", f"{ORDERS}{ORDER_ID}/cancel/")]


# AC-002-4: an order id refused before anything is sent


def read(client: Client, order_id: object) -> object:
    return client.get_crypto_api_order_info(order_id)  # pyright: ignore[reportArgumentType]


def cancel(client: Client, order_id: object) -> object:
    return client.cancel_crypto_api_order(order_id)  # pyright: ignore[reportArgumentType]


CALLS = [read, cancel]
USABLE = "order_id must be a non-empty id without '/', '?' or '#', and not '.' or '..'"


REFUSALS = [
    pytest.param((5, TypeError, "order_id must be a str, not int"), id="int"),
    pytest.param((None, TypeError, "order_id must be a str, not NoneType"), id="none"),
    *[
        pytest.param((order_id, ValueError, USABLE), id=label)
        for label, order_id in (
            ("empty", ""),
            ("slash", "a/b"),
            ("query", "a?b"),
            ("fragment", "a#b"),
            ("dot", "."),
            ("dot-dot", ".."),
        )
    ],
]


@pytest.mark.parametrize("call", CALLS, ids=["read", "cancel"])
@pytest.mark.parametrize("refusal", REFUSALS)
def test_an_order_id_refused_sends_nothing(
    client: Client,
    http: HttpMock,
    call: Callable[[Client, object], object],
    refusal: tuple[object, type[Exception], str],
):
    order_id, error, message = refusal

    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        call(keyed(client), order_id)

    assert http.calls == []
