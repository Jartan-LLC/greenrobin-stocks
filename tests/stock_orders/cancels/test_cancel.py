"""The cancel: one body-less POST, sent once and resent only after a 401, its answer read once."""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    StockOrder,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.stock_orders.cancels.support import (
    ORDERS_URL,
    REFUSAL_BODY,
    cancel,
    cancel_answer,
    cancel_url,
    requests,
    resting_order,
)
from tests.support import ANSWER_CLAUSE, order_id_refusal

pytestmark = pytest.mark.unit

ORDER_ID: str = resting_order()["id"]
# The request path names a URL with every id segment redacted.
REDACTED_CANCEL_URL = f"{ORDERS_URL}{{id}}/cancel/"
REFUSED_VALUES = [
    pytest.param("", id="empty"),
    pytest.param("a/b", id="slash"),
    pytest.param("..\\x", id="backslash"),
    pytest.param("a?b", id="question-mark"),
    pytest.param("a#b", id="hash"),
    pytest.param("a\tb", id="tab"),
    pytest.param("a\nb", id="newline"),
    pytest.param("a\x00b", id="nul"),
    pytest.param("a b", id="space"),
    pytest.param(".", id="dot"),
    pytest.param("..", id="dot-dot"),
    pytest.param("a.b", id="inner-dot"),
    pytest.param("%2e%2e", id="percent-encoded"),
    pytest.param("a\u00e9", id="non-ascii-letter"),
]
REFUSED_TYPES = [pytest.param(1, id="int"), pytest.param(None, id="None")]


def test_an_accepted_cancel_sends_one_body_less_post_and_returns_none(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), json=cancel_answer())

    assert client.cancel_stock_order(ORDER_ID) is None

    assert requests(http) == [cancel(ORDER_ID)]
    assert "content-type" not in http.calls[0].request.headers


@pytest.mark.parametrize("status", [200, 204])
def test_an_answer_with_no_body_returns_none(client: Client, http: HttpMock, status: int):
    http.post(cancel_url(ORDER_ID), status=status)

    assert client.cancel_stock_order(ORDER_ID) is None

    assert requests(http) == [cancel(ORDER_ID)]


def test_an_order_sent_back_is_returned_as_a_stock_order(client: Client, http: HttpMock):
    http.post(cancel_url(ORDER_ID), json=resting_order())

    order = client.cancel_stock_order(ORDER_ID)

    assert isinstance(order, StockOrder)
    assert order.id == ORDER_ID
    assert order.raw == resting_order()
    assert requests(http) == [cancel(ORDER_ID)]


def resting_order_without_id() -> dict[str, Any]:
    """The recorded resting order with its ``id`` removed."""
    order = resting_order()
    del order["id"]
    return order


def resting_order_with_unreadable_quantity() -> dict[str, Any]:
    """The recorded resting order with a ``quantity`` no decimal field reads."""
    order = resting_order()
    order["quantity"] = ["synthetic"]
    return order


# Each is a success reply that holds no order with an id, and isn't one that signals an
# accepted cancel: no body, or {}.
UNREADABLE_REPLIES = [
    pytest.param(resting_order_with_unreadable_quantity(), id="unreadable-field"),
    pytest.param([], id="list"),
    pytest.param("synthetic", id="string"),
    pytest.param({"detail": "synthetic"}, id="object-without-id"),
    pytest.param(resting_order_without_id(), id="order-without-id"),
]


@pytest.mark.parametrize("reply", UNREADABLE_REPLIES)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_response_after_one_post(
    client: Client, http: HttpMock, reply: object
):
    http.post(cancel_url(ORDER_ID), json=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_stock_order(ORDER_ID)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(error).startswith(
        f"unexpected answer: POST {REDACTED_CANCEL_URL}, status 200: "
        "the reply can't be read as an order ("
    )
    assert str(error).endswith(
        f"; {ANSWER_CLAUSE}; the cancel may have been accepted, so read the order back before "
        "cancelling it again"
    )
    assert ORDER_ID not in str(error)
    assert requests(http) == [cancel(ORDER_ID)]


# #45: each failure raises after the one POST


def test_a_refused_cancel_raises_with_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), status=400, json=REFUSAL_BODY)

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 400
    assert raised.value.body == REFUSAL_BODY
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_server_error_raises_with_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 500
    assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_timeout_raises_after_one_post(client: Client, http: HttpMock):
    http.post(cancel_url(ORDER_ID), body=httpx2.ReadTimeout("synthetic"))

    with pytest.raises(RequestTimeoutError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert (raised.value.status, raised.value.body) == (None, None)
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_503_is_not_retried(client: Client, http: HttpMock, harness_run: HarnessRun):
    http.post(cancel_url(ORDER_ID), status=503, json={"detail": "synthetic"})

    with pytest.raises(RetryLaterError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 503
    assert requests(http) == [cancel(ORDER_ID)]
    assert harness_run.clock.waits == []


# A 401 gets one resend, the same body-less POST, once the session is renewed; a second 401 is
# refused


def test_a_cancel_answered_401_is_resent_once_with_the_same_body(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.post(cancel_url(ORDER_ID), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(ORDER_ID), json=resting_order())

    order = client.cancel_stock_order(ORDER_ID)

    assert order is not None
    assert order.raw == resting_order()
    assert requests(http) == [cancel(ORDER_ID), cancel(ORDER_ID)]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert http.calls[1].request.headers["Authorization"] == RENEWED_AUTHORIZATION


def test_a_cancel_answered_401_twice_is_refused_after_two_posts(client: Client, http: HttpMock):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    http.post(cancel_url(ORDER_ID), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(ORDER_ID), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(ORDER_ID), json=cancel_answer())  # answers only a third POST

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 401
    assert requests(http) == [cancel(ORDER_ID), cancel(ORDER_ID)]


# A refused order_id sends nothing


@pytest.mark.parametrize("order_id", REFUSED_VALUES)
def test_an_order_id_that_would_change_the_path_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: str
):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        client.cancel_stock_order(order_id)

    assert http.calls == []
    assert str(raised.value) == order_id_refusal(order_id)


@pytest.mark.parametrize("order_id", REFUSED_TYPES)
def test_an_order_id_that_isnt_a_string_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(
        TypeError, match=rf"^order_id must be a str, not {type(order_id).__name__}$"
    ):
        client.cancel_stock_order(order_id)  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []
