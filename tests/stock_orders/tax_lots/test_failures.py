"""A tax-lot sell against a refusal, a server error, a retry-later, a timeout, an unreadable
reply and a 401.

On both clients and for each branch kind, each case answers the reads and fails the one POST; the
method raises the request path's exception, sends that POST once and waits for no retry. A failure
of the POST after it was sent, except a 4xx refusal other than a 408 or 409, carries the note that
the order may have been placed, naming the ref_id the POST carried. Each runs inside the leak check
with the listing's account numbers, their URLs and the lot ids planted, so neither the exception
nor any record carries one. A 401 is the one exception: once the session is renewed, the POST is
sent once more with the same body, and a second 401 is refused.
"""

import json
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import install_session_hook
from greenrobin_stocks._stock_orders._history import ORDERS_URL
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.leak_check import leak_check
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.stock_orders.tax_lots.support import (
    LOTS,
    PLANTED,
    POST_REQUEST,
    SALE_REQUESTS,
    SYMBOL,
    WHOLE_LOTS,
    answer_sale,
    order_answer,
    posted,
    rejection,
    requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

KINDS = [
    pytest.param({"lots": LOTS}, id="market"),
    pytest.param({"lots": WHOLE_LOTS, "limit_price": "0.3900"}, id="limit"),
]
REFUSALS = [
    pytest.param((400, rejection("synthetic: order not accepted")), id="400"),
    pytest.param((500, {"detail": "synthetic: server error"}), id="500"),
]
# Each asks for a short wait, which a GET would take and retry; an order POST never does.
RETRY_LATER = [pytest.param(429, id="429"), pytest.param(503, id="503")]
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)


def placed_outcome(http: HttpMock) -> str:
    """``PLACED_OUTCOME`` naming the ``ref_id`` the one POST carried."""
    return f"{PLACED_OUTCOME}; its ref_id is {posted(http)['ref_id']}"


def placed_note(http: HttpMock) -> str:
    """The note a failure of the one POST carries, naming the ``ref_id`` it carried."""
    outcome = placed_outcome(http)
    return f"{outcome[:1].upper()}{outcome[1:]}."


# Failures of the POST after it was sent, each with the kind it raises.
SENT_FAILURES = [
    pytest.param({"status": 502, "body": "synthetic gateway page"}, RequestRefusedError, id="502"),
    pytest.param(
        {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="read-timeout"
    ),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")},
        ConnectionFailedError,
        id="dropped-connection",
    ),
]
# Tax-lot placement's NOT_PLACED, whose home is tests/stock_orders/placement/test_failures.py.
NOT_PLACED = [
    pytest.param(
        {"status": 400, "json": rejection("synthetic: order not accepted")},
        RequestRefusedError,
        id="400",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


def order_without_id() -> dict[str, Any]:
    """The recorded accepted order with its ``id`` removed."""
    order = order_answer()
    del order["id"]
    return order


def order_with_unreadable_quantity() -> dict[str, Any]:
    """The recorded accepted order with a ``quantity`` no decimal field reads."""
    order = order_answer()
    order["quantity"] = ["synthetic"]
    return order


# Each is a success reply that holds no order with an id: the body the reply carries, or
# None for no body.
UNREADABLE_REPLIES = [
    pytest.param(order_with_unreadable_quantity(), id="unreadable-field"),
    pytest.param([], id="list"),
    pytest.param("synthetic", id="string"),
    pytest.param(None, id="no-body"),
    pytest.param({"detail": "synthetic"}, id="object-without-id"),
    pytest.param(order_without_id(), id="order-without-id"),
]


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_refused_post_raises_robinhoods_status_and_body_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    arguments: dict[str, Any],
    refusal: tuple[int, dict[str, Any]],
):
    status, body = refusal
    answer_sale(http, post={"status": status, "json": body})

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    assert str(error).startswith(f"Robinhood refused: POST {ORDERS_URL}, status {status}")
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_post_that_fails_after_it_was_sent_notes_the_order_may_have_been_placed(
    client: Client,
    http: HttpMock,
    arguments: dict[str, Any],
    reply: dict[str, Any],
    kind: type[Exception],
):
    answer_sale(http, post=reply)

    with pytest.raises(kind) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    assert type(raised.value) is kind
    assert raised.value.__notes__ == [placed_note(http)]
    assert requests(http) == SALE_REQUESTS


@pytest.mark.parametrize(("reply", "kind"), NOT_PLACED)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_refused_or_unsent_post_carries_no_note(
    client: Client,
    http: HttpMock,
    arguments: dict[str, Any],
    reply: dict[str, Any],
    kind: type[Exception],
):
    answer_sale(http, post=reply)

    with pytest.raises(kind) as raised:
        client.order_sell_tax_lot(SYMBOL, **arguments)

    assert type(raised.value) is kind
    assert not hasattr(raised.value, "__notes__")
    assert requests(http) == SALE_REQUESTS


@pytest.mark.parametrize("arguments", KINDS)
def test_a_timed_out_post_raises_timed_out_after_one_attempt(
    client: Client, http: HttpMock, harness_run: HarnessRun, arguments: dict[str, Any]
):
    answer_sale(http, post={"body": httpx2.ReadTimeout("synthetic timeout")})

    with pytest.raises(RequestTimeoutError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, None, None)
    assert str(error).startswith(f"timed out: POST {ORDERS_URL}")
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("status", RETRY_LATER)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_retry_later_on_the_post_raises_at_once_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    arguments: dict[str, Any],
    status: int,
):
    post = {"status": status, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}}
    answer_sale(http, post=post)

    with pytest.raises(RetryLaterError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status) == ("POST", ORDERS_URL, status)
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("reply", UNREADABLE_REPLIES)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_response_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    arguments: dict[str, Any],
    reply: object,
):
    answer_sale(http, post={"status": 201, **({"body": ""} if reply is None else {"json": reply})})

    with pytest.raises(UnexpectedResponseError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, reply)
    assert str(error).endswith(f"; {placed_outcome(http)}; {ANSWER_CLAUSE}")
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []


# A 401 to the POST gets one resend, the same body and so the same ref_id, once the session is
# renewed; a second 401 is refused


def posts(http: HttpMock) -> list[httpx2.Request]:
    return [call.request for call in http.calls if call.request.method == "POST"]


@pytest.mark.parametrize("arguments", KINDS)
def test_a_post_answered_401_is_resent_once_with_the_same_body(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    answer_sale(http, post={"status": 401, "json": {"detail": "synthetic"}})
    http.post(ORDERS_URL, status=201, json=order_answer())

    client.order_sell_tax_lot(SYMBOL, **arguments)

    first, second = posts(http)
    assert (second.url, second.content) == (first.url, first.content)
    assert json.loads(first.content)["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert second.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert requests(http) == [*SALE_REQUESTS, POST_REQUEST]


@pytest.mark.parametrize("arguments", KINDS)
def test_a_post_answered_401_twice_is_refused_after_two_posts(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    answer_sale(http, post={"status": 401, "json": {"detail": "synthetic"}})
    http.post(ORDERS_URL, status=401, json={"detail": "synthetic"})
    http.post(ORDERS_URL, status=201, json=order_answer())  # answers only a third POST

    with pytest.raises(RequestRefusedError) as raised:
        client.order_sell_tax_lot(SYMBOL, **arguments)

    assert raised.value.status == 401
    first, second = posts(http)
    assert second.content == first.content
