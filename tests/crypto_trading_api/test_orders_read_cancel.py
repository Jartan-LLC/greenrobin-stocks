"""One order read and one cancel on both clients.

The read is the account read, then one signed GET of the v2 order with the account's number;
the cancel is one signed POST to v2 with no body. The cancel takes a 2xx JSON string, as v2
answers, and a 2xx ``text/plain`` answer that isn't JSON as success; the read still raises for
a ``text/plain`` answer, and the cancel raises for a non-JSON answer of any other type.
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
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    NOT_TEXT,
    ON_ACCOUNT,
    ORDER_ID,
    ORDERS,
    ORDERS_URL,
    assert_signed_request,
    keyed,
    methods_sent,
    on_account,
    order,
    serve_account,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

ORDER_URL = f"{ORDERS_URL}{ORDER_ID}/"
CANCEL_URL = f"{ORDERS_URL}{ORDER_ID}/cancel/"
# A refusal's body, shaped as v2 answers an id it doesn't know: an object keyed type and errors.
NOT_FOUND = {"type": "client_error", "errors": [{"attr": None, "detail": "Not found."}]}
SUBMITTED = f"Cancel request has been submitted for order {ORDER_ID}"


# One order, one signed GET


def test_one_order_is_the_account_read_then_one_signed_get(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    serve_account(http)
    http.get(ORDER_URL, query=ON_ACCOUNT, json=order(state="filled"))

    read = keyed(client).get_crypto_api_order_info(ORDER_ID)

    assert isinstance(read, CryptoApiOrder)
    assert (read.id, read.state) == (ORDER_ID, "filled")
    assert methods_sent(http) == [ACCOUNT_READ, ("GET", on_account(f"{ORDERS}{ORDER_ID}/"))]
    for call in http.calls:
        assert call.request.content == b""
        assert_signed_request(call.request, harness_run.clock.now())


# An order Robinhood doesn't know


def test_an_unknown_order_raises_refused_with_status_and_body(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDER_URL, status=404, json=NOT_FOUND)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_order_info(ORDER_ID)

    assert (raised.value.status, raised.value.body) == (404, NOT_FOUND)


def test_a_text_answer_to_the_read_still_raises(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDER_URL, body="synthetic text")

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_order_info(ORDER_ID)


# The cancel, one signed POST with no body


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
        pytest.param(
            {"body": SUBMITTED, "headers": {"Content-Type": "Text/Plain; charset=utf-8"}},
            id="text-with-charset",
        ),
        pytest.param({"body": ""}, id="empty"),
        pytest.param({"json": {}}, id="empty-object"),
        pytest.param({"json": None}, id="null"),
        pytest.param({"json": "synthetic"}, id="json-string"),
        pytest.param({"json": ""}, id="empty-json-string"),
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


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(["synthetic"], "CryptoApiOrder: expected a JSON object", id="list"),
        pytest.param(5, "CryptoApiOrder: expected a JSON object", id="number"),
        pytest.param(
            order(average_price="synthetic"),
            "CryptoApiOrder.average_price: expected a decimal number",
            id="unreadable-field",
        ),
    ],
)
def test_a_cancel_answer_that_cant_be_read_says_the_cancel_may_have_been_accepted(
    client: Client, http: HttpMock, answer: object, reason: str
):
    http.post(CANCEL_URL, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        "https://trading.robinhood.com/api/{id}/crypto/trading/orders/{id}/cancel/",
        200,
        answer,
    )
    assert str(error).endswith(
        f"the cancel may have been accepted, but its reply can't be read: {reason}"
    )
    assert "synthetic" not in str(error)
    assert isinstance(error.__cause__, UnreadableFieldError)
    assert methods_sent(http) == [("POST", f"{ORDERS}{ORDER_ID}/cancel/")]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"detail": "gateway"}, id="gateway"),
        pytest.param(order(id=None), id="null-id"),
        pytest.param(order(id=""), id="empty-id"),
    ],
)
def test_a_cancel_answer_with_no_order_id_says_the_cancel_may_have_been_accepted(
    client: Client, http: HttpMock, answer: object
):
    http.post(CANCEL_URL, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        "https://trading.robinhood.com/api/{id}/crypto/trading/orders/{id}/cancel/",
        200,
        answer,
    )
    assert str(error).endswith("the cancel may have been accepted, but its reply has no order id")
    assert methods_sent(http) == [("POST", f"{ORDERS}{ORDER_ID}/cancel/")]


def test_a_cancel_answer_naming_another_order_says_the_cancel_may_have_been_accepted(
    client: Client, http: HttpMock
):
    answer = order(id="cccccccc-0000-4000-8000-000000000001", state="canceled")
    http.post(CANCEL_URL, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.status, error.body) == (200, answer)
    assert str(error).endswith(
        "the cancel may have been accepted, but its reply names another order"
    )
    assert methods_sent(http) == [("POST", f"{ORDERS}{ORDER_ID}/cancel/")]


@pytest.mark.parametrize(("content_type", "text"), NOT_TEXT)
def test_a_cancel_answer_neither_json_nor_text_says_the_cancel_may_have_been_accepted(
    client: Client, http: HttpMock, content_type: str, text: str
):
    http.post(CANCEL_URL, body=text, headers={"Content-Type": content_type})

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        "https://trading.robinhood.com/api/{id}/crypto/trading/orders/{id}/cancel/",
        200,
        text,
    )
    assert str(error).endswith(
        "the cancel may have been accepted, but its reply is neither JSON nor text/plain"
    )
    assert methods_sent(http) == [("POST", f"{ORDERS}{ORDER_ID}/cancel/")]


def test_a_cancel_answer_that_cant_be_decoded_says_so(client: Client, http: HttpMock):
    http.post(CANCEL_URL, body=b"not gzip", headers={"Content-Encoding": "gzip"})

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert (error.status, error.body) == (None, None)
    assert str(error).endswith("the cancel may have been accepted, but its reply can't be decoded")


# A failed cancel raises its kind and is never resent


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


# An order id refused before anything is sent


def read(client: Client, order_id: object) -> object:
    return client.get_crypto_api_order_info(order_id)  # pyright: ignore[reportArgumentType]


def cancel(client: Client, order_id: object) -> object:
    return client.cancel_crypto_api_order(order_id)  # pyright: ignore[reportArgumentType]


CALLS = [read, cancel]
REFUSALS = [
    pytest.param((5, TypeError, "order_id must be a str, not int"), id="int"),
    pytest.param((None, TypeError, "order_id must be a str, not NoneType"), id="none"),
    *[
        pytest.param(
            (order_id, ValueError, f"order_id must be a Robinhood order id, not {order_id!r}"),
            id=label,
        )
        for label, order_id in (
            ("empty", ""),
            ("slash", "a/b"),
            ("query", "a?b"),
            ("fragment", "a#b"),
            ("dot", "."),
            ("dot-dot", ".."),
            ("inner-dot", "a.b"),
            ("backslash", "a\\b"),
            ("percent", "a%2fb"),
            ("space", "a b"),
            ("tab", "a\tb"),
            ("newline", "a\nb"),
            ("trailing-newline", "a\n"),
            ("nul", "a\x00b"),
            ("non-ascii-letter", "\u00e9"),
            ("non-ascii-digit", "\u0661"),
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


def test_an_order_id_of_ascii_letters_digits_and_dashes_is_sent_as_given(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(f"{ORDERS_URL}aZ09-x/", json=order(id="aZ09-x"))

    keyed(client).get_crypto_api_order_info("aZ09-x")

    assert methods_sent(http) == [ACCOUNT_READ, ("GET", on_account(f"{ORDERS}aZ09-x/"))]
