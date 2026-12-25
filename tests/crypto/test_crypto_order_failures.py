"""Crypto order failures (#45, #68): one POST, resent only after a 401, and every failure raises.

A timeout, a transport error, a 4xx or 5xx answer to the order's POST or a reply to it that
can't be read as an order raises the request path's exception after exactly one POST; a failed
pairs or quote read raises before any POST. A failure of the POST after it was sent, except a 4xx
refusal other than a 408 or 409, carries the note that the order may have been placed, naming
the ``ref_id`` sent, and so does an unreadable reply's message. A 401 to
the POST gets one resend, the same body and so the same ``ref_id``, once the session is renewed.
Nothing is logged in place of raising, and every request is answered by the suite mock.
"""

import json
import re
from collections.abc import Callable

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoOrder,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    BRANCHES,
    DOGE_PAIR_ID,
    FAILURES,
    ORDERS_URL,
    PAGE_FAILURES,
    PAIRS_URL,
    Branch,
    Failure,
    account,
    assert_not_logged_instead,
    count,
    fixture,
    notes,
    on_client,
    order_quote,
    order_reply,
    page,
    placed_note,
    posted_body,
    quote_url,
    register_order_reads,
    sent_requests,
    watch_logs,
)
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.support import ANSWER_CLAUSE, REMOVED

# The outcome an unreadable reply's message ends with, before the ref_id: placed_note's clause.
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)

pytestmark = pytest.mark.unit


def register(http: HttpMock, branch: Branch) -> None:
    register_order_reads(http, quote=order_quote() if branch.market else None)


# A timeout or transport error on the POST raises after exactly one POST; one after the POST
# was sent says the order may have been placed, a refused connection doesn't


@pytest.mark.parametrize(
    ("raised", "error", "detail", "note"),
    [
        (
            httpx2.ReadTimeout("synthetic timeout"),
            RequestTimeoutError,
            "no answer came within the timeout",
            True,
        ),
        (
            httpx2.WriteTimeout("synthetic timeout"),
            RequestTimeoutError,
            "the request wasn't sent within the timeout",
            True,
        ),
        (
            httpx2.ConnectError("synthetic"),
            ConnectionFailedError,
            "the connection couldn't be made",
            False,
        ),
        (
            httpx2.RemoteProtocolError("synthetic"),
            ConnectionFailedError,
            "the server broke HTTP or closed the connection without an answer",
            True,
        ),
    ],
    ids=["read-timeout", "write-timeout", "connect", "protocol"],
)
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_post_that_times_out_or_fails_is_sent_once(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    branch: Branch,
    raised: Exception,
    error: type[Exception],
    detail: str,
    note: bool,
):
    watch_logs(caplog)
    register(http, branch)
    http.post(ORDERS_URL, body=raised)

    with pytest.raises(error) as caught:
        branch.call(client)

    assert re.fullmatch(
        rf"[a-z ]+: POST {re.escape(ORDERS_URL)}: {re.escape(detail)}", str(caught.value)
    )
    assert notes(caught.value) == ([placed_note(posted_body(http)["ref_id"])] if note else [])
    assert count(http, "POST", ORDERS_URL) == 1
    assert sent_requests(http)[-1] == ("POST", ORDERS_URL)
    assert_not_logged_instead(caplog)


# A 400 in the committed rejection's shape raises with its status and body


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_rejected_post_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, branch: Branch
):
    watch_logs(caplog)
    rejection = fixture("crypto_buy_doge", "003")
    register(http, branch)
    http.post(ORDERS_URL, status=400, json=rejection)

    with pytest.raises(RequestRefusedError) as caught:
        branch.call(client)

    error = caught.value
    assert type(error) is RequestRefusedError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        ORDERS_URL,
        400,
        rejection,
    )
    assert list(rejection) == ["account_id"]
    assert count(http, "POST", ORDERS_URL) == 1
    assert_not_logged_instead(caplog)


# A server error raises after exactly one POST; a 503 is never retried


@pytest.mark.parametrize("status", [500, 502, 503, 504])
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_server_error_raises_after_one_post(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, branch: Branch, status: int
):
    watch_logs(caplog)
    register(http, branch)
    http.post(ORDERS_URL, status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as caught:
        branch.call(client)

    assert caught.value.status == status
    assert isinstance(caught.value, RetryLaterError) == (status == 503)
    assert count(http, "POST", ORDERS_URL) == 1
    assert_not_logged_instead(caplog)


def test_a_503_with_retry_after_is_still_sent_once(client: Client, http: HttpMock):
    register_order_reads(http)
    http.post(ORDERS_URL, status=503, json={}, headers={"Retry-After": "0"})

    with pytest.raises(RetryLaterError):
        client.order_buy_crypto_limit("DOGE", "10", "0.01")

    assert count(http, "POST", ORDERS_URL) == 1


# A failure of the POST once it was sent, except a 4xx refusal other than a 408 or 409, says the
# order may have been placed in a note; such a 4xx refusal says nothing of the kind


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_502_to_the_post_says_the_order_may_have_been_placed(
    client: Client, http: HttpMock, branch: Branch
):
    register(http, branch)
    http.post(ORDERS_URL, status=502, body="synthetic gateway page")

    with pytest.raises(RequestRefusedError) as caught:
        branch.call(client)

    error = caught.value
    assert type(error) is RequestRefusedError
    assert notes(error) == [placed_note(posted_body(http)["ref_id"])]
    assert str(error) == f"Robinhood refused: POST {ORDERS_URL}, status 502"
    assert (error.status, error.body) == (502, "synthetic gateway page")
    assert count(http, "POST", ORDERS_URL) == 1


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_400_to_the_post_carries_no_note(client: Client, http: HttpMock, branch: Branch):
    register(http, branch)
    http.post(ORDERS_URL, status=400, json=fixture("crypto_buy_doge", "003"))

    with pytest.raises(RequestRefusedError) as caught:
        branch.call(client)

    assert type(caught.value) is RequestRefusedError
    assert caught.value.status == 400
    assert notes(caught.value) == []


# A reply to the POST that can't be read as an order is a request failure: the order may
# have been placed, and after a RequestFailedError a caller reads the open orders and the
# recent order history


@pytest.mark.parametrize(
    ("reply", "field"),
    [
        ([], "CryptoOrder: expected a JSON object"),
        (order_reply(price="synthetic"), "CryptoOrder.price: expected a decimal number"),
    ],
    ids=["list", "unreadable-field"],
)
@pytest.mark.parametrize("branch", BRANCHES)
def test_an_unreadable_reply_to_the_post_is_a_request_failure(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    branch: Branch,
    reply: object,
    field: str,
):
    watch_logs(caplog)
    register(http, branch)
    http.post(ORDERS_URL, status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        branch.call(client)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, reply)
    assert str(error) == (
        f"unexpected answer: POST {ORDERS_URL}, status 201: the reply can't be read as an order "
        f"({field}); {PLACED_OUTCOME}; its ref_id is {posted_body(http)['ref_id']}; "
        f"{ANSWER_CLAUSE}"
    )
    assert count(http, "POST", ORDERS_URL) == 1
    assert sent_requests(http)[-1] == ("POST", ORDERS_URL)
    assert_not_logged_instead(caplog)


# A JSON object with no order id in reply to the POST isn't an order: it is a request
# failure too, since the order may have been placed


@pytest.mark.parametrize(
    "reply",
    [{}, {"detail": "gateway"}, order_reply(id=REMOVED), order_reply(id="")],
    ids=["empty-object", "detail", "order-without-id", "empty-id"],
)
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_reply_to_the_post_with_no_order_id_is_a_request_failure(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    branch: Branch,
    reply: dict[str, object],
):
    watch_logs(caplog)
    register(http, branch)
    http.post(ORDERS_URL, status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        branch.call(client)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, reply)
    assert str(error) == (
        f"unexpected answer: POST {ORDERS_URL}, status 201: the reply can't be read as an order "
        f"(it has no id); {PLACED_OUTCOME}; its ref_id is {posted_body(http)['ref_id']}; "
        f"{ANSWER_CLAUSE}"
    )
    assert count(http, "POST", ORDERS_URL) == 1
    assert sent_requests(http)[-1] == ("POST", ORDERS_URL)
    assert_not_logged_instead(caplog)


# A 401 to the POST gets one resend, the same body, once the session is renewed


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_post_answered_401_is_resent_once_with_the_same_ref_id(
    client: Client, http: HttpMock, branch: Branch
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    register(http, branch)
    http.post(ORDERS_URL, status=401, json={"detail": "synthetic"})
    http.post(ORDERS_URL, status=201, json=order_reply())

    order = branch.call(client)

    posts = [call.request for call in http.calls if call.request.method == "POST"]
    assert len(posts) == 2
    first, second = (json.loads(post.content) for post in posts)
    assert first == second
    assert first["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert posts[1].headers["Authorization"] == RENEWED_AUTHORIZATION
    assert isinstance(order, CryptoOrder)
    assert order.raw == order_reply()


# A failed pairs or quote read raises, and no POST is sent


@pytest.mark.parametrize("failure", PAGE_FAILURES)
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_failed_pairs_read_sends_no_post(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    branch: Branch,
    failure: Failure,
):
    watch_logs(caplog)
    reply, error = failure
    http.get(ACCOUNTS_URL, query={}, json=page(account()))
    http.get(PAIRS_URL, query={}, **reply)

    with pytest.raises(error):
        branch.call(client)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]
    assert_not_logged_instead(caplog)


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")), id="buy"),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), id="sell-by-price"
        ),
        pytest.param(
            on_client(lambda c: c.order_crypto("DOGE", "1", "buy", amount_in="price")),
            id="order_crypto",
        ),
    ],
)
def test_a_failed_quote_read_sends_no_post(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    watch_logs(caplog)
    reply, error = failure
    register_order_reads(http)
    http.get(quote_url(DOGE_PAIR_ID), **reply)

    with pytest.raises(error):
        call(client)

    assert count(http, "POST", ORDERS_URL) == 0
    assert sent_requests(http)[-1] == ("GET", quote_url(DOGE_PAIR_ID))
    assert_not_logged_instead(caplog)


# An order nothing answers fails on the mock, never on the network


def test_an_unanswered_order_fails_on_the_mock(client: Client, http: HttpMock):
    register_order_reads(http)

    with pytest.raises(ConnectionFailedError, match=r"the connection couldn't be made$"):
        client.order_buy_crypto_limit("DOGE", "10", "0.01")

    assert http.unmatched() == [f"POST {ORDERS_URL}"]
    assert count(http, "POST", ORDERS_URL) == 1
    http.reset()
