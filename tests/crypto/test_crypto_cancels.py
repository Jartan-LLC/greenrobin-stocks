"""Crypto cancels (#68, #19): one body-less POST per cancel, resent only after a 401.

A cancel returns ``None`` for an empty answer and the order Robinhood sends back otherwise;
every failure raises after exactly one POST, a reply that can't be read as an order as a
request failure. Cancel-all reads the open orders, then cancels each by its id, in order,
once, and after a failed cancel still tries the rest; an open order whose id or record can't be
read is counted, not cancelled. Then it raises ``CancelAllError`` for a failed cancel or a
counted order. Nothing is logged in place of raising, and every request is answered by the
suite mock.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    CryptoOrder,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto import history
from greenrobin_stocks._request import install_session_hook
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import NUMMUS, HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    FEE_LISTS,
    NOT_KNOWN_CLOSED,
    ORDER_ID_A,
    ORDER_ID_B,
    ORDER_ID_C,
    ORDERS_URL,
    REMOVED,
    UNREADABLE_ORDER_FIELDS,
    assert_not_logged_instead,
    count,
    fixture,
    history_order,
    next_link,
    open_order,
    order_cancel_url,
    page,
    register_crypto_account,
    register_pages,
    sent_requests,
    watch_logs,
)
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.sessions import support as sessions
from tests.sessions.renewal_support import refresh_posts

pytestmark = pytest.mark.unit

# The crypto account listing, which every read here sends first.
LISTING = ("GET", ACCOUNTS_URL)


@pytest.fixture(autouse=True)
def one_crypto_account(http: HttpMock) -> None:
    """The login's one crypto account, in the listing cancel-all reads first."""
    register_crypto_account(http)


REFUSAL = {"detail": "Order cannot be cancelled."}
# The request path names a URL with every id segment redacted.
REDACTED_CANCEL_URL = f"{NUMMUS}/orders/{{id}}/cancel/"
# The outcome an unreadable cancel reply's message ends with.
CANCEL_OUTCOME = (
    "the cancel may have been accepted, so read the order back before cancelling it again"
)


def posts(http: HttpMock) -> list[str]:
    return [url for method, url in sent_requests(http) if method == "POST"]


# One body-less POST; an empty answer is None, an order is a CryptoOrder


@pytest.mark.parametrize("reply", [{"json": {}}, {}], ids=["empty-object", "no-body"])
def test_a_cancel_with_an_empty_answer_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(order_cancel_url(ORDER_ID_A), **reply)

    assert client.cancel_crypto_order(ORDER_ID_A) is None

    assert sent_requests(http) == [("POST", order_cancel_url(ORDER_ID_A))]
    assert http.calls[0].request.content == b""


@pytest.mark.parametrize("fees", FEE_LISTS)
def test_a_cancel_answered_with_an_order_returns_it(
    client: Client, http: HttpMock, fees: list[Any]
):
    answer = history_order(ORDER_ID_A, state="canceled", fees=fees)
    http.post(order_cancel_url(ORDER_ID_A), json=answer)

    order = client.cancel_crypto_order(ORDER_ID_A)

    assert type(order) is CryptoOrder
    assert (order.id, order.state, order.raw) == (ORDER_ID_A, "canceled", answer)
    assert count(http, "POST", order_cancel_url(ORDER_ID_A)) == 1


# A refused or failed cancel raises with status and body, one POST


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


# A timeout or transport error raises its class after one POST, never resent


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


# A 401 to the cancel gets one resend, the same body, once the session is renewed


def test_a_cancel_answered_401_is_resent_once_with_the_same_body(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    answer = history_order(ORDER_ID_A, state="canceled")
    http.post(order_cancel_url(ORDER_ID_A), status=401, json={"detail": "synthetic"})
    http.post(order_cancel_url(ORDER_ID_A), status=200, json=answer)

    order = client.cancel_crypto_order(ORDER_ID_A)

    cancels = [call.request for call in http.calls if call.request.method == "POST"]
    assert [str(post.url) for post in cancels] == [order_cancel_url(ORDER_ID_A)] * 2
    assert [post.content for post in cancels] == [b"", b""]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert cancels[1].headers["Authorization"] == RENEWED_AUTHORIZATION
    assert order is not None
    assert order.raw == answer


# A reply that can't be read as an order is a request failure, after the one POST: the
# cancel may have been accepted


@pytest.mark.parametrize(
    ("reply", "field"),
    [
        ([], "CryptoOrder: expected a JSON object"),
        (
            history_order(ORDER_ID_A, price="synthetic"),
            "CryptoOrder.price: expected a decimal number",
        ),
    ],
    ids=["list", "unreadable-field"],
)
def test_an_unreadable_cancel_reply_is_a_request_failure(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, reply: Any, field: str
):
    watch_logs(caplog)
    http.post(order_cancel_url(ORDER_ID_A), status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        client.cancel_crypto_order(ORDER_ID_A)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        201,
        reply,
    )
    assert str(error).endswith(f"the reply can't be read as an order ({field}); {CANCEL_OUTCOME}")
    assert type(error.__cause__) is UnreadableFieldError
    assert sent_requests(http) == [("POST", order_cancel_url(ORDER_ID_A))]
    assert_not_logged_instead(caplog)


# A non-empty JSON object with no order id isn't an order: a request failure too, since the
# cancel may have been accepted; an empty object is still None


@pytest.mark.parametrize(
    "reply",
    [
        {"detail": "gateway"},
        history_order(ORDER_ID_A, state="canceled", id=REMOVED),
        history_order(ORDER_ID_A, state="canceled", id=""),
    ],
    ids=["detail", "order-without-id", "empty-id"],
)
def test_a_cancel_reply_with_no_order_id_is_a_request_failure(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, reply: dict[str, Any]
):
    watch_logs(caplog)
    http.post(order_cancel_url(ORDER_ID_A), status=200, json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        client.cancel_crypto_order(ORDER_ID_A)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(error).endswith(
        f"the reply can't be read as an order (it has no id); {CANCEL_OUTCOME}"
    )
    assert sent_requests(http) == [("POST", order_cancel_url(ORDER_ID_A))]
    assert_not_logged_instead(caplog)


# Cancel-all reads the history, then cancels each open order by id, in order


@pytest.mark.parametrize("fees", FEE_LISTS)
def test_cancel_all_cancels_each_open_order_in_order(
    client: Client, http: HttpMock, fees: list[Any]
):
    http.get(
        ORDERS_URL,
        query={},
        json=page(
            open_order(ORDER_ID_A, fees=fees),
            history_order(ORDER_ID_C),
            open_order(ORDER_ID_B, fees=fees),
        ),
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
        LISTING,
        ("GET", ORDERS_URL),
        ("POST", order_cancel_url(ORDER_ID_A)),
        ("POST", order_cancel_url(ORDER_ID_B)),
    ]
    assert [call.request.content for call in http.calls[2:]] == [b"", b""]


# A received cancel_url is never requested


def test_cancel_all_never_requests_the_received_cancel_url(client: Client, http: HttpMock):
    foreign = f"{NUMMUS}/orders/{ORDER_ID_C}/cancel/"
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A, cancel_url=foreign)))
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(foreign, json={})

    client.cancel_all_crypto_orders()

    assert posts(http) == [order_cancel_url(ORDER_ID_A)]


# No open order, no POST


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
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL)]


# A failed cancel doesn't stop the rest; CancelAllError holds both lists


THREE_OPEN = page(open_order(ORDER_ID_A), open_order(ORDER_ID_B), open_order(ORDER_ID_C))


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, id="400"),
        pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, id="500"),
        # A 2xx answer that isn't JSON is a failed cancel, though the order may be cancelled.
        pytest.param({"status": 200, "body": "<html>"}, UnexpectedResponseError, id="2xx-not-json"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="connect"
        ),
    ],
)
def test_cancel_all_tries_every_order_after_a_failed_cancel(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, Any],
    kind: type[Exception],
):
    watch_logs(caplog)
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), **reply)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids) == ((ORDER_ID_A, ORDER_ID_C), (ORDER_ID_B,))
    assert type(error.__cause__) is kind
    assert error.__suppress_context__
    assert posts(http) == [
        order_cancel_url(ORDER_ID_A),
        order_cancel_url(ORDER_ID_B),
        order_cancel_url(ORDER_ID_C),
    ]
    assert_not_logged_instead(caplog)


def test_an_order_filled_between_the_read_and_its_cancel_is_named_failed(
    client: Client, http: HttpMock
):
    # Robinhood refuses the cancel of an order that filled after the history was read.
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), status=400, json=REFUSAL)
    http.post(order_cancel_url(ORDER_ID_B), json={})
    http.post(order_cancel_url(ORDER_ID_C))

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids) == ((ORDER_ID_B, ORDER_ID_C), (ORDER_ID_A,))
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        400,
        REFUSAL,
    )
    assert str(error) == (
        f"Cancel-all failed: POST {REDACTED_CANCEL_URL}, status 400: "
        "1 of 3 cancels failed, the first with RequestRefusedError"
    )
    for order_id in (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C):
        assert order_id not in str(error)
    assert not isinstance(error, RequestRefusedError)


def test_the_first_of_several_failed_cancels_is_the_cause(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), body=httpx2.ReadTimeout("synthetic timeout"))
    http.post(order_cancel_url(ORDER_ID_B), status=400, json=REFUSAL)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids) == ((ORDER_ID_C,), (ORDER_ID_A, ORDER_ID_B))
    assert type(error.__cause__) is RequestTimeoutError
    assert (error.status, error.body) == (None, None)
    assert str(error).endswith("2 of 3 cancels failed, the first with RequestTimeoutError")
    for order_id in (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C):
        assert count(http, "POST", order_cancel_url(order_id)) == 1


# Only a RequestFailedError counts as a failed cancel: any other exception stops the run


class SyntheticStopError(Exception):
    """An exception no request raises, standing in for one such as a failed session renewal."""


def test_an_exception_other_than_a_request_failure_stops_cancel_all_unwrapped(
    client: Client, http: HttpMock
):
    stop = SyntheticStopError("synthetic")
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), body=stop)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(SyntheticStopError) as caught:
        client.cancel_all_crypto_orders()

    assert caught.value is stop
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_B)]


ORDER_ID_D = "d0de0000-0000-4000-8000-00000000000d"
ORDER_ID_E = "e0de0000-0000-4000-8000-00000000000e"


def test_an_exception_that_stops_cancel_all_notes_its_counts_and_no_id(
    client: Client, http: HttpMock
):
    ids = (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C, ORDER_ID_D, ORDER_ID_E)
    cancelled, failed, stopped, _, _ = ids
    http.get(ORDERS_URL, query={}, json=page(*map(open_order, ids)))
    http.post(order_cancel_url(cancelled), json={})
    http.post(order_cancel_url(failed), status=400, json=REFUSAL)
    http.post(order_cancel_url(stopped), body=SyntheticStopError("synthetic"))

    with pytest.raises(SyntheticStopError) as caught:
        client.cancel_all_crypto_orders()

    assert caught.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
    ]


def test_an_exception_on_the_first_cancel_notes_none_cancelled(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A), open_order(ORDER_ID_B)))
    http.post(order_cancel_url(ORDER_ID_A), body=SyntheticStopError("synthetic"))

    with pytest.raises(SyntheticStopError) as caught:
        client.cancel_all_crypto_orders()

    assert caught.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
    ]


def test_a_keyboard_interrupt_raised_inside_the_routine_stops_cancel_all_with_the_counting_note(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    # Raised inside the routine, before the second cancel is sent, where the run lets it pass
    # to the method's guard, which adds the note.
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), json={})
    real_send_cancel = history.send_cancel

    def interrupted(state: ClientState, order_id: str) -> Routine[CryptoOrder | None]:
        if order_id == ORDER_ID_B:
            raise KeyboardInterrupt
        return (yield from real_send_cancel(state, order_id))

    monkeypatch.setattr(history, "send_cancel", interrupted)

    with pytest.raises(KeyboardInterrupt) as caught:
        client.cancel_all_crypto_orders()

    assert caught.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
    ]
    assert posts(http) == [order_cancel_url(ORDER_ID_A)]


def test_cancel_all_with_every_cancel_failed_names_none_cancelled(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A), open_order(ORDER_ID_B)))
    http.post(order_cancel_url(ORDER_ID_A), status=400, json=REFUSAL)
    http.post(order_cancel_url(ORDER_ID_B), status=400, json=REFUSAL)

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert (caught.value.cancelled_ids, caught.value.failed_ids) == ((), (ORDER_ID_A, ORDER_ID_B))


# Each cancel's answer is read as the one-order cancel reads it: one that can't be read as an
# order, or has no order id, is a failed cancel, since the cancel may have been accepted


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        pytest.param({"detail": "gateway"}, "it has no id", id="detail"),
        pytest.param([], "CryptoOrder: expected a JSON object", id="list"),
        pytest.param(
            history_order(ORDER_ID_B, state="canceled", id=REMOVED),
            "it has no id",
            id="order-without-id",
        ),
        pytest.param(
            history_order(ORDER_ID_B, price="synthetic"),
            "CryptoOrder.price: expected a decimal number",
            id="unreadable-field",
        ),
    ],
)
def test_cancel_all_counts_an_unreadable_cancel_answer_as_failed(
    client: Client, http: HttpMock, reply: Any, reason: str
):
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    http.post(order_cancel_url(ORDER_ID_A), json=history_order(ORDER_ID_A, state="canceled"))
    http.post(order_cancel_url(ORDER_ID_B), status=200, json=reply)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids) == ((ORDER_ID_A, ORDER_ID_C), (ORDER_ID_B,))
    cause = error.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.method, cause.url, cause.status, cause.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(cause).endswith(f"the reply can't be read as an order ({reason}); {CANCEL_OUTCOME}")
    assert posts(http) == [
        order_cancel_url(ORDER_ID_A),
        order_cancel_url(ORDER_ID_B),
        order_cancel_url(ORDER_ID_C),
    ]


# An order read twice, as when it moves across a page boundary, is cancelled and returned once


def test_cancel_all_cancels_an_order_read_twice_once(client: Client, http: HttpMock):
    register_pages(
        http,
        ORDERS_URL,
        [open_order(order_id) for order_id in (ORDER_ID_A, ORDER_ID_B, ORDER_ID_B, ORDER_ID_C)],
        per_page=2,
        query={},
    )
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), status=400, json=REFUSAL)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert (caught.value.cancelled_ids, caught.value.failed_ids) == (
        (ORDER_ID_A, ORDER_ID_C),
        (ORDER_ID_B,),
    )
    assert posts(http) == [
        order_cancel_url(ORDER_ID_A),
        order_cancel_url(ORDER_ID_B),
        order_cancel_url(ORDER_ID_C),
    ]


def test_cancel_all_returns_an_order_read_twice_once(client: Client, http: HttpMock):
    read = [open_order(ORDER_ID_A), open_order(ORDER_ID_B), open_order(ORDER_ID_A, state="queued")]
    register_pages(http, ORDERS_URL, read, per_page=2, query={})
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), json={})

    cancelled = client.cancel_all_crypto_orders()

    assert [(order.id, order.state) for order in cancelled] == [
        (ORDER_ID_A, "confirmed"),
        (ORDER_ID_B, "confirmed"),
    ]
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_B)]


# A 401 to a cancel gets one resend once the session is renewed, as the one-order cancel's


def test_cancel_all_resends_a_cancel_answered_401_once(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A), open_order(ORDER_ID_B)))
    http.post(order_cancel_url(ORDER_ID_A), status=401, json={"detail": "synthetic"})
    http.post(order_cancel_url(ORDER_ID_A), status=200, json={})
    http.post(order_cancel_url(ORDER_ID_B), status=400, json=REFUSAL)

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert (caught.value.cancelled_ids, caught.value.failed_ids) == ((ORDER_ID_A,), (ORDER_ID_B,))
    cancels = [call.request for call in http.calls if call.request.method == "POST"]
    assert [str(post.url) for post in cancels] == [
        order_cancel_url(ORDER_ID_A),
        order_cancel_url(ORDER_ID_A),
        order_cancel_url(ORDER_ID_B),
    ]
    assert [post.content for post in cancels] == [b"", b"", b""]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert cancels[1].headers["Authorization"] == RENEWED_AUTHORIZATION


# A refresh answered 429 holds the session's renewals off: the later cancels' 401s send no
# refresh, and every cancel fails


def test_cancel_all_sends_one_refresh_when_the_first_cancel_s_renewal_is_answered_429(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
):
    # GIVEN a client logged in from a stored session, its token inside its lifetime
    settings = harness_run.client._state.get(SessionState).settings
    record = sessions.saved_record(issued_at=harness_run.clock.now(), expires_in=3600)
    sessions.write_session_file(settings.session_file, record)
    sessions.accept_check(http)
    logged_out_client.login()
    http.reset()
    # AND one crypto account, three open orders whose cancels are answered 401, and a
    # refresh answered 429
    register_crypto_account(http)
    http.get(ORDERS_URL, query={}, json=THREE_OPEN)
    for order_id in (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C):
        http.post(order_cancel_url(order_id), status=401, json={"detail": "synthetic"})
    http.post(
        sessions.TOKEN_URL, status=429, headers={"Retry-After": "30"}, json={"detail": "later"}
    )

    # WHEN every open order is cancelled
    with pytest.raises(CancelAllError) as caught:
        logged_out_client.cancel_all_crypto_orders()

    # THEN the first cancel's renewal sent the one refresh, and each later one was held off
    assert len(refresh_posts(http.calls)) == 1
    error = caught.value
    assert (error.cancelled_ids, error.failed_ids) == ((), (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C))
    assert type(error.__cause__) is RetryLaterError
    assert posts(http) == [
        order_cancel_url(ORDER_ID_A),
        sessions.TOKEN_URL,
        order_cancel_url(ORDER_ID_B),
        order_cancel_url(ORDER_ID_C),
    ]


# A failing history page sends no POST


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


# An open order cancel-all can't name or read isn't cancelled: the others are, then
# CancelAllError counts it and points to the Robinhood app, naming no order id

UNUSABLE_IDS: list[Any] = [
    pytest.param(unusable, id=name)
    for name, unusable in (
        ("absent", REMOVED),
        ("null", None),
        ("dot-dot", ".."),
        ("dot", "."),
        ("slash", "a/b"),
        ("percent", "%2e%2e"),
        ("backslash", "a\\b"),
        ("newline", "a\nb"),
    )
]
# An open history item that can't be read: a field value, an item that isn't an object, and a
# cancel_url that is set but isn't text.
UNREADABLE_OPEN_ITEMS: list[Any] = [
    *(
        pytest.param(open_order(ORDER_ID_B, **{case.values[0]: case.values[1]}), id=case.id)
        for case in UNREADABLE_ORDER_FIELDS
    ),
    *(pytest.param(case.values[0], id=case.id) for case in NOT_KNOWN_CLOSED),
]
ONE_UNCANCELLED = (
    f"Cancel-all failed: GET {ORDERS_URL}: 1 open order with an id or record that can't be"
    " read wasn't cancelled: cancel it in the Robinhood app"
)


def assert_the_others_cancelled_and_one_counted(http: HttpMock, error: CancelAllError) -> None:
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (
        (ORDER_ID_A, ORDER_ID_C),
        (),
        1,
    )
    assert str(error) == ONE_UNCANCELLED
    assert (error.method, error.url, error.status, error.body) == ("GET", ORDERS_URL, None, None)
    assert type(error.__cause__) is UnexpectedResponseError
    for order_id in (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C):
        assert order_id not in str(error)
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_C)]


@pytest.mark.parametrize("unusable", UNUSABLE_IDS)
def test_cancel_all_cancels_the_others_and_counts_an_open_order_with_an_unusable_id(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, unusable: Any
):
    watch_logs(caplog)
    bad = open_order(ORDER_ID_B, id=unusable, cancel_url=order_cancel_url(ORDER_ID_B))
    read = [open_order(ORDER_ID_A), bad, open_order(ORDER_ID_C)]
    register_pages(http, ORDERS_URL, read, per_page=2, query={})
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert_the_others_cancelled_and_one_counted(http, caught.value)
    assert_not_logged_instead(caplog)


@pytest.mark.parametrize("unreadable", UNREADABLE_OPEN_ITEMS)
def test_cancel_all_cancels_the_others_and_counts_an_open_order_it_can_t_read(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, unreadable: Any
):
    watch_logs(caplog)
    read = [open_order(ORDER_ID_A), unreadable, open_order(ORDER_ID_C)]
    register_pages(http, ORDERS_URL, read, per_page=1, query={})
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert_the_others_cancelled_and_one_counted(http, caught.value)
    assert_not_logged_instead(caplog)


def test_cancel_all_counts_the_uncancelled_beside_a_failed_cancel(client: Client, http: HttpMock):
    bad_id = open_order(ORDER_ID_D, id=None)
    unreadable = open_order(ORDER_ID_E, created_at="not a time")
    read = [open_order(ORDER_ID_A), bad_id, open_order(ORDER_ID_B), unreadable]
    http.get(ORDERS_URL, query={}, json=page(*read))
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_B), status=400, json=REFUSAL)

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (
        (ORDER_ID_A,),
        (ORDER_ID_B,),
        2,
    )
    assert type(error.__cause__) is RequestRefusedError
    assert str(error) == (
        f"Cancel-all failed: POST {REDACTED_CANCEL_URL}, status 400: "
        "1 of 2 cancels failed, the first with RequestRefusedError; "
        "2 open orders with an id or record that can't be read weren't cancelled: "
        "cancel them in the Robinhood app"
    )
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_B)]


def test_cancel_all_with_no_open_order_it_can_name_sends_no_post(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query={}, json=page(open_order(ORDER_ID_A, id=None)))

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    assert (caught.value.cancelled_ids, caught.value.failed_ids) == ((), ())
    assert caught.value.uncancelled == 1
    assert posts(http) == []


def test_an_exception_that_stops_cancel_all_notes_the_uncancelled_too(
    client: Client, http: HttpMock
):
    read = [open_order(ORDER_ID_A, id=None), open_order(ORDER_ID_B), open_order(ORDER_ID_C)]
    http.get(ORDERS_URL, query={}, json=page(*read))
    http.post(order_cancel_url(ORDER_ID_B), body=SyntheticStopError("synthetic"))

    with pytest.raises(SyntheticStopError) as caught:
        client.cancel_all_crypto_orders()

    assert caught.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
        " 1 open order with an id or record that can't be read wasn't cancelled:"
        " cancel it in the Robinhood app."
    ]


# Cancel-all builds only the open orders: a closed one it can't read is skipped


@pytest.mark.parametrize(("field", "value"), UNREADABLE_ORDER_FIELDS)
def test_cancel_all_skips_a_closed_order_a_field_can_t_read(
    client: Client, http: HttpMock, field: str, value: str
):
    http.get(
        ORDERS_URL,
        query={},
        json=page(
            open_order(ORDER_ID_A),
            history_order(ORDER_ID_B, **{field: value}),
            open_order(ORDER_ID_C),
        ),
    )
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_C), json={})

    cancelled = client.cancel_all_crypto_orders()

    assert [order.id for order in cancelled] == [ORDER_ID_A, ORDER_ID_C]
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_C)]
