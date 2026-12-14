"""Every method against a refused, failed or timed-out order POST, or an unreadable reply.

Each case serves the lookup and the listing, the default listed last, and fails the one POST: the
method raises the request path's exception after exactly that POST and waits for no retry. A failure
of the POST after it was sent, except a 4xx refusal other than a 408 or 409, carries the note that
the order may have been placed. A refused POST and an off-tick refusal run inside the leak check
with the listing's synthetic numbers and URLs planted, and with a given account number; no record
from placement's own loggers is emitted. Every request is served by the suite mock, which fails the
run on an unmatched one.
"""

import json
import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook
from tests.client.test_core_imports import within
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.option_orders.placement.support import (
    ACCOUNT_URLS,
    COMMITTED_TICKS,
    LISTING,
    METHODS,
    NUMBERS,
    ORDERS_URL,
    PRICE_METHODS,
    SECOND,
    answer_listing,
    answer_lookup,
    answer_placement,
    answer_post,
    call,
    entries,
    lookup_requests,
    order_answer,
    order_post,
    place,
    requests,
)
from tests.request.leak_check import leak_check
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

PLANTED = (*NUMBERS, *ACCOUNT_URLS)
PLACED_NOTE = (
    "The order may have been placed, so read the open orders and the recent order history "
    "before placing it again."
)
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
# Option placement's NOT_PLACED, whose home is tests/stock_orders/placement/test_failures.py.
NOT_PLACED = [
    pytest.param(
        {"status": 400, "json": {"detail": "synthetic: order not accepted"}},
        RequestRefusedError,
        id="400",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


def answer_reads(http: HttpMock, name: str) -> None:
    answer_lookup(http, name)
    answer_listing(http)


def one_post(http: HttpMock, name: str) -> None:
    """The lookup's reads, the listing and exactly one POST were sent."""
    sent = requests(http)
    assert sent[:-1] == [*lookup_requests(name), LISTING]
    assert sent[-1] == order_post(sent[-1][3])


# A refusal carries Robinhood's status and body


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("status", "body"),
    [
        pytest.param(400, {"detail": "synthetic: order not accepted"}, id="400"),
        pytest.param(500, {"detail": "synthetic: server error"}, id="500"),
    ],
)
def test_a_refused_post_raises_its_status_and_body_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    name: str,
    status: int,
    body: dict[str, Any],
):
    answer_reads(http, name)
    answer_post(http, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        call(client, name)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    one_post(http, name)
    assert harness_run.clock.waits == []


# A timeout or a failed connection, never resent: only a 401 resends the POST


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("failure", "error"),
    [
        pytest.param(httpx2.ReadTimeout("synthetic timeout"), RequestTimeoutError, id="timeout"),
        pytest.param(
            httpx2.ConnectError("synthetic connect error"), ConnectionFailedError, id="connect"
        ),
    ],
)
def test_a_post_that_times_out_or_cant_connect_raises_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    name: str,
    failure: Exception,
    error: type[RequestFailedError],
):
    answer_reads(http, name)
    answer_post(http, body=failure)

    with pytest.raises(error) as raised, leak_check(*PLANTED):
        call(client, name)

    assert (raised.value.method, raised.value.url, raised.value.status) == (
        "POST",
        ORDERS_URL,
        None,
    )
    one_post(http, name)
    assert harness_run.clock.waits == []


# A failure of the POST after it was sent says in a note that the order may have been placed,
# with the account given in the query too; a 4xx refusal other than a 408 or 409 and a POST
# never sent say nothing of the kind


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
def test_a_post_that_fails_after_it_was_sent_notes_the_order_may_have_been_placed(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    answer_reads(http, name)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised, leak_check(*PLANTED):
        call(client, name)

    assert type(raised.value) is kind
    assert raised.value.__notes__ == [PLACED_NOTE]
    one_post(http, name)


@pytest.mark.parametrize("name", METHODS)
def test_a_post_to_a_given_account_that_fails_after_it_was_sent_carries_the_note(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name)
    answer_listing(http, entries())
    answer_post(http, SECOND, status=502, body="synthetic gateway page")

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        place(client, name, account_number=SECOND)

    assert raised.value.__notes__ == [PLACED_NOTE]
    assert requests(http)[-1][2] == {"account_numbers": SECOND}


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(("reply", "kind"), NOT_PLACED)
def test_a_refused_or_unsent_post_carries_no_note(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    answer_reads(http, name)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised:
        call(client, name)

    assert type(raised.value) is kind
    assert not hasattr(raised.value, "__notes__")
    one_post(http, name)


# A success reply that holds no order with an id is a request failure: the order may have
# been placed, and a caller reads the open orders after a RequestFailedError


def order_without_id() -> dict[str, Any]:
    """The captured order record with its ``id`` removed."""
    order = order_answer()
    del order["id"]
    return order


NOT_AN_OBJECT = "OptionOrder: expected a JSON object"
NO_ID = "it has no id"
NO_BODY = "it has no body"
# Each: the reply as served, the body the error carries (None for no body), and the reason
# its message gives.
UNREADABLE_REPLIES = [
    pytest.param({"body": b""}, None, NO_BODY, id="no-body"),
    pytest.param({"json": []}, [], NOT_AN_OBJECT, id="list"),
    pytest.param({"json": "an order"}, "an order", NOT_AN_OBJECT, id="string"),
    pytest.param(
        {"json": {**order_answer(), "price": "synthetic"}},
        {**order_answer(), "price": "synthetic"},
        "OptionOrder.price: expected a decimal number",
        id="unreadable-field",
    ),
    pytest.param({"json": {"detail": "synthetic"}}, {"detail": "synthetic"}, NO_ID, id="no-id"),
    pytest.param({"json": order_without_id()}, order_without_id(), NO_ID, id="order-without-id"),
]
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(("reply", "body", "reason"), UNREADABLE_REPLIES)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], body: object, reason: str
):
    answer_reads(http, name)
    answer_post(http, status=201, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        call(client, name)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, body)
    assert str(error) == (
        f"Unexpected answer: POST {ORDERS_URL}, status 201: the reply can't be read as an order "
        f"({reason}); {PLACED_OUTCOME}"
    )
    if reason not in {NO_ID, NO_BODY}:
        assert type(error.__cause__) is UnreadableFieldError
    one_post(http, name)


# A 401 to the POST gets one resend, the same body and so the same ref_id, once the
# session is renewed


@pytest.mark.parametrize("name", METHODS)
def test_a_post_answered_401_is_resent_once_with_the_same_body(
    client: Client, http: HttpMock, name: str
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    answer_reads(http, name)
    answer_post(http, status=401, json={"detail": "synthetic"})
    answer_post(http, status=201, json=order_answer())

    order = call(client, name)

    posts = [c.request for c in http.calls if c.request.method == "POST"]
    assert len(posts) == 2
    first, second = (json.loads(post.content) for post in posts)
    assert first == second
    assert first["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert posts[1].headers["Authorization"] == RENEWED_AUTHORIZATION
    assert order.raw == order_answer()


# Leaks: the given account number and the listing's numbers and URLs


@pytest.mark.parametrize("name", METHODS)
def test_a_refused_post_to_a_given_account_leaks_neither_its_number_nor_its_url(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name)
    answer_listing(http, entries())
    answer_post(http, SECOND, status=400, json={"detail": "synthetic: order not accepted"})

    with pytest.raises(RequestRefusedError), leak_check(*PLANTED):
        place(client, name, account_number=SECOND)

    assert requests(http)[-2] == LISTING


@pytest.mark.parametrize("name", PRICE_METHODS)
def test_an_off_tick_refusal_with_a_given_account_leaks_nothing(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name, COMMITTED_TICKS)
    answer_listing(http, entries())
    answer_post(http, SECOND)
    price = "limit_price" if "_stop_limit" in name else "price"

    with pytest.raises(ValueError, match="tick"), leak_check(*PLANTED):
        place(client, name, account_number=SECOND, **{price: "0.37"})

    assert requests(http) == lookup_requests(name)


@pytest.mark.parametrize("name", METHODS)
def test_a_placement_and_a_refusal_emit_no_record_of_placements_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    caplog.set_level(logging.DEBUG)
    answer_placement(http, name)

    call(client, name)
    with pytest.raises(ValueError, match="quantity"):
        place(client, name, quantity=0)

    assert [r for r in caplog.records if within(r.name, "greenrobin_stocks._option_orders")] == []
