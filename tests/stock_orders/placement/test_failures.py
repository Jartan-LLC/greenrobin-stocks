"""Every stock order method against a refusal, a server error, a retry-later, a timeout, an
unreadable reply and a 401 on its POST.

On both clients, each case answers the reads and fails the one POST; the method raises the
request path's exception, sends that POST once and waits for no retry. A failure of the POST
after it was sent, except a 4xx refusal other than 408 or 409, carries the note that the order
may have been placed, naming the ref_id the POST carried.
Each runs inside the leak check with the listing's account numbers and URLs planted, so neither
the exception nor any record carries one. A 401 is the one exception: once the session is
renewed, the POST is sent once more with the same body, and a second 401 is refused.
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
from tests.stock_orders.placement.support import (
    CALLS,
    NUMBERS,
    PLACEMENT_REQUESTS,
    POST_REQUEST,
    URLS,
    Call,
    answer_instrument,
    answer_listing,
    answer_post,
    answer_quote,
    call_ids,
    order_answer,
    posted,
    rejection,
    requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

PLANTED = (*NUMBERS, *URLS)
REFUSALS = [
    pytest.param(
        (400, rejection("non-field", "synthetic: order not accepted")), id="400-non-field"
    ),
    pytest.param((400, rejection("price", "synthetic: price not accepted")), id="400-price"),
    pytest.param((500, {"detail": "synthetic: server error"}), id="500"),
]
# Each asks for a short wait, which a GET would take and retry; an order POST never does.
RETRY_LATER = [pytest.param(429, id="429"), pytest.param(503, id="503")]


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


NOT_AN_OBJECT = "StockOrder: expected a JSON object"
NO_ID = "it has no id"
# Each is a success reply that holds no order with an id: the body the reply carries, or
# None for no body, and the reason its error's message gives.
UNREADABLE_REPLIES = [
    pytest.param(
        order_with_unreadable_quantity(),
        "StockOrder.quantity: expected a decimal number",
        id="unreadable-field",
    ),
    pytest.param([], NOT_AN_OBJECT, id="list"),
    pytest.param("synthetic", NOT_AN_OBJECT, id="string"),
    pytest.param(None, "it has no body", id="no-body"),
    pytest.param({"detail": "synthetic"}, NO_ID, id="object-without-id"),
    pytest.param(order_without_id(), NO_ID, id="order-without-id"),
]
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
    pytest.param({"status": 408, "json": {"detail": "synthetic"}}, RequestRefusedError, id="408"),
    pytest.param({"status": 409, "json": {"detail": "synthetic"}}, RequestRefusedError, id="409"),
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
# Failures of the POST that carry no note by noting_outcome's rule, each with the kind it raises.
NOT_PLACED = [
    pytest.param(
        {"status": 400, "json": rejection("non-field", "synthetic: order not accepted")},
        RequestRefusedError,
        id="400",
    ),
    pytest.param(
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
        id="429",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


def answer_reads(http: HttpMock) -> None:
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)


def place(client: Client, call: Call) -> None:
    name, positional, keywords = call
    getattr(client, name)(*positional, **keywords)


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_refused_post_raises_robinhoods_status_and_body_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    call: Call,
    refusal: tuple[int, dict[str, Any]],
):
    status, body = refusal
    answer_reads(http)
    answer_post(http, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    assert str(error).startswith(f"Robinhood refused: POST {ORDERS_URL}, status {status}")
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_timed_out_post_raises_timed_out_after_one_attempt(
    client: Client, http: HttpMock, harness_run: HarnessRun, call: Call
):
    answer_reads(http)
    answer_post(http, body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, None, None)
    assert str(error).startswith(f"timed out: POST {ORDERS_URL}")
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("status", RETRY_LATER)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_retry_later_on_the_post_raises_at_once_after_one_post(
    client: Client, http: HttpMock, harness_run: HarnessRun, call: Call, status: int
):
    answer_reads(http)
    answer_post(
        http, status=status, json={"detail": "synthetic: retry later"}, headers={"Retry-After": "1"}
    )

    with pytest.raises(RetryLaterError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status) == ("POST", ORDERS_URL, status)
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize(("reply", "reason"), UNREADABLE_REPLIES)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_response_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, harness_run: HarnessRun, call: Call, reply: object, reason: str
):
    answer_reads(http)
    answer_post(http, status=201, **({"body": ""} if reply is None else {"json": reply}))

    with pytest.raises(UnexpectedResponseError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, reply)
    assert str(error) == (
        f"unexpected answer: POST {ORDERS_URL}, status 201: the reply can't be read as an order "
        f"({reason}); {ANSWER_CLAUSE}; {placed_outcome(http)}"
    )
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []


# A failure of the POST after it was sent, a 408 or 409 included, says in a note that the order
# may have been placed; any other 4xx refusal and a POST never sent say nothing of the kind


@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_post_that_fails_after_it_was_sent_notes_the_order_may_have_been_placed(
    client: Client, http: HttpMock, call: Call, reply: dict[str, Any], kind: type[Exception]
):
    answer_reads(http)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised, leak_check(*PLANTED):
        place(client, call)

    assert type(raised.value) is kind
    assert notes(raised.value) == [placed_note(http)]
    assert requests(http) == PLACEMENT_REQUESTS


@pytest.mark.parametrize(("reply", "kind"), NOT_PLACED)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_refused_or_unsent_post_carries_no_note(
    client: Client, http: HttpMock, call: Call, reply: dict[str, Any], kind: type[Exception]
):
    answer_reads(http)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised:
        place(client, call)

    assert type(raised.value) is kind
    assert notes(raised.value) == []
    assert requests(http) == PLACEMENT_REQUESTS


# A 401 to the POST gets one resend, the same body and so the same ref_id, once the session is
# renewed; a second 401 is refused


def posts(http: HttpMock) -> list[httpx2.Request]:
    return [call.request for call in http.calls if call.request.method == "POST"]


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_post_answered_401_is_resent_once_with_the_same_body(
    client: Client, http: HttpMock, call: Call
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    answer_reads(http)
    answer_post(http, status=401, json={"detail": "synthetic"})
    answer_post(http, status=201, json=order_answer())

    place(client, call)

    first, second = posts(http)
    assert (second.url, second.content) == (first.url, first.content)
    assert json.loads(first.content)["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert second.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert requests(http) == [*PLACEMENT_REQUESTS, POST_REQUEST]


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_post_answered_401_twice_is_refused_after_two_posts(
    client: Client, http: HttpMock, call: Call
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    answer_reads(http)
    answer_post(http, status=401, json={"detail": "synthetic"})
    answer_post(http, status=401, json={"detail": "synthetic"})
    answer_post(http, status=201, json=order_answer())  # answers only a third POST

    with pytest.raises(RequestRefusedError) as raised:
        place(client, call)

    assert raised.value.status == 401
    assert notes(raised.value) == []
    first, second = posts(http)
    assert second.content == first.content
