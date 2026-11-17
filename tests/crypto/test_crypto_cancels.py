"""Crypto cancels (CAP-003 ST-002, #68, #19): one body-less POST per cancel, never resent.

A cancel returns ``None`` for an empty answer and the order Robinhood sends back otherwise;
every failure raises after exactly one POST. Cancel-all reads the open orders, checks every
id, then cancels each by its id, in order, and stops at the first failed cancel. Nothing is
logged in place of raising, and every request is answered by the suite mock.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoOrder,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import NUMMUS, HttpMock
from tests.crypto.support import (
    ORDER_ID_A,
    ORDER_ID_B,
    ORDER_ID_C,
    ORDERS_URL,
    REMOVED,
    assert_not_logged_instead,
    count,
    fixture,
    history_order,
    next_link,
    open_order,
    order_cancel_url,
    page,
    register_pages,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

REFUSAL = {"detail": "Order cannot be cancelled."}
# The request path names a URL with every id segment redacted.
REDACTED_CANCEL_URL = f"{NUMMUS}/orders/{{id}}/cancel/"


def posts(http: HttpMock) -> list[str]:
    return [url for method, url in sent_requests(http) if method == "POST"]


# AC-002-1: one body-less POST; an empty answer is None, an order is a CryptoOrder


@pytest.mark.parametrize("reply", [{"json": {}}, {}], ids=["empty-object", "no-body"])
def test_a_cancel_with_an_empty_answer_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(order_cancel_url(ORDER_ID_A), **reply)

    assert client.cancel_crypto_order(ORDER_ID_A) is None

    assert sent_requests(http) == [("POST", order_cancel_url(ORDER_ID_A))]
    assert http.calls[0].request.content == b""


def test_a_cancel_answered_with_an_order_returns_it(client: Client, http: HttpMock):
    answer = history_order(ORDER_ID_A, state="canceled")
    http.post(order_cancel_url(ORDER_ID_A), json=answer)

    order = client.cancel_crypto_order(ORDER_ID_A)

    assert type(order) is CryptoOrder
    assert (order.id, order.state, order.raw) == (ORDER_ID_A, "canceled", answer)
    assert count(http, "POST", order_cancel_url(ORDER_ID_A)) == 1


# AC-002-1b, AC-002-1c: a refused or failed cancel raises with status and body, one POST


@pytest.mark.parametrize("status", [400, 404, 500, 503])
def test_a_refused_cancel_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, status: int
):
    watch_logs(caplog)
    http.post(order_cancel_url(ORDER_ID_A), status=status, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as caught:
        client.cancel_crypto_order(ORDER_ID_A)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        status,
        REFUSAL,
    )
    if status == 400:
        assert type(error) is RequestRefusedError
    assert count(http, "POST", order_cancel_url(ORDER_ID_A)) == 1
    assert_not_logged_instead(caplog)


# AC-002-1d: a timeout or transport error raises its class after one POST, never resent


@pytest.mark.parametrize(
    ("raised", "error"),
    [
        (httpx2.ReadTimeout("synthetic timeout"), RequestTimeoutError),
        (httpx2.ConnectError("synthetic"), ConnectionFailedError),
    ],
    ids=["timeout", "connect"],
)
def test_a_cancel_that_times_out_or_fails_is_sent_once(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    raised: Exception,
    error: type[Exception],
):
    watch_logs(caplog)
    http.post(order_cancel_url(ORDER_ID_A), body=raised)

    with pytest.raises(error):
        client.cancel_crypto_order(ORDER_ID_A)

    assert count(http, "POST", order_cancel_url(ORDER_ID_A)) == 1
    assert_not_logged_instead(caplog)


# SD-3: an answer that isn't an order object raises after the one POST


def test_a_cancel_answered_with_a_list_raises_after_one_post(client: Client, http: HttpMock):
    http.post(order_cancel_url(ORDER_ID_A), json=[])

    with pytest.raises(UnreadableFieldError, match=r"^CryptoOrder: "):
        client.cancel_crypto_order(ORDER_ID_A)

    assert count(http, "POST", order_cancel_url(ORDER_ID_A)) == 1


# AC-002-2: cancel-all reads the history, then cancels each open order by id, in order


def test_cancel_all_cancels_each_open_order_in_order(client: Client, http: HttpMock):
    http.get(
        ORDERS_URL,
        query={},
        json=page(open_order(ORDER_ID_A), history_order(ORDER_ID_C), open_order(ORDER_ID_B)),
    )
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B))

    cancelled = client.cancel_all_crypto_orders()

    assert [(order.id, order.state) for order in cancelled] == [
        (ORDER_ID_A, "confirmed"),
        (ORDER_ID_B, "confirmed"),
    ]
    assert all(type(order) is CryptoOrder for order in cancelled)
    assert sent_requests(http) == [
        ("GET", ORDERS_URL),
        ("POST", order_cancel_url(ORDER_ID_A)),
        ("POST", order_cancel_url(ORDER_ID_B)),
    ]
    assert [call.request.content for call in http.calls[1:]] == [b"", b""]


# AC-002-2b: a received cancel_url is never requested


def test_cancel_all_never_requests_the_received_cancel_url(client: Client, http: HttpMock):
    foreign = f"{NUMMUS}/orders/{ORDER_ID_C}/cancel/"
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A, cancel_url=foreign)))
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(foreign, json={})

    client.cancel_all_crypto_orders()

    assert posts(http) == [order_cancel_url(ORDER_ID_A)]


# AC-002-2c: no open order, no POST


@pytest.mark.parametrize(
    "history",
    [
        pytest.param(fixture("get_all_crypto_orders"), id="empty"),
        pytest.param(
            page(history_order(ORDER_ID_A), history_order(ORDER_ID_B, state="cancelled")),
            id="filled-and-cancelled",
        ),
    ],
)
def test_cancel_all_with_no_open_order_sends_no_post(
    client: Client, http: HttpMock, history: dict[str, Any]
):
    http.get(ORDERS_URL, query={}, json=history)

    assert client.cancel_all_crypto_orders() == []
    assert sent_requests(http) == [("GET", ORDERS_URL)]


# AC-002-2d: the first failed cancel raises and stops the rest


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, id="400"),
        pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, id="500"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
        ),
    ],
)
def test_cancel_all_stops_at_the_first_failed_cancel(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, Any],
    error: type[Exception],
):
    watch_logs(caplog)
    http.get(
        ORDERS_URL,
        query={},
        json=page(open_order(ORDER_ID_A), open_order(ORDER_ID_B), open_order(ORDER_ID_C)),
    )
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), **reply)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(error) as caught:
        client.cancel_all_crypto_orders()

    if "status" in reply:
        assert isinstance(caught.value, RequestRefusedError)
        assert (caught.value.status, caught.value.body) == (reply["status"], REFUSAL)
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_B)]
    assert count(http, "POST", order_cancel_url(ORDER_ID_C)) == 0
    assert_not_logged_instead(caplog)


# AC-002-2e: a failing history page sends no POST


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param(
            {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"
        ),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
        ),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_cancel_all_with_a_failing_history_page_sends_no_post(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, Any],
    error: type[Exception],
):
    watch_logs(caplog)
    http.get(
        ORDERS_URL,
        query={},
        json={
            "next": next_link(ORDERS_URL, {}, 1),
            "previous": None,
            "results": [open_order(ORDER_ID_A)],
        },
    )
    http.get(ORDERS_URL, query={"cursor": "1"}, **reply)
    http.post(order_cancel_url(ORDER_ID_A), json={})

    with pytest.raises(error):
        client.cancel_all_crypto_orders()

    assert posts(http) == []
    assert_not_logged_instead(caplog)


# SD-3: an open order without a usable id raises before any POST


@pytest.mark.parametrize(
    "unusable",
    [REMOVED, None, "..", ".", "a/b"],
    ids=["absent", "null", "dot-dot", "dot", "slash"],
)
def test_cancel_all_refuses_an_unusable_open_order_id_before_any_post(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, unusable: Any
):
    watch_logs(caplog)
    bad = open_order(ORDER_ID_B, id=unusable, cancel_url=order_cancel_url(ORDER_ID_B))
    register_pages(http, ORDERS_URL, [open_order(ORDER_ID_A), bad], per_page=2, query={})
    http.post(order_cancel_url(ORDER_ID_A), json={})

    with pytest.raises(
        UnexpectedResponseError,
        match=r"^Unexpected answer: GET https://nummus\.robinhood\.com/orders/: "
        r"open order has no usable id$",
    ) as caught:
        client.cancel_all_crypto_orders()

    assert (caught.value.method, caught.value.url, caught.value.body) == ("GET", ORDERS_URL, bad)
    assert posts(http) == []
    assert_not_logged_instead(caplog)
