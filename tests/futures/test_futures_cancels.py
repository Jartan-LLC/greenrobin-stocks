"""Futures cancel-one (#84) on both clients: a POST from the order id, resent only after a 401.

The cancel resolves the login's futures account, then sends a POST to the cancel endpoint,
built from the caller's order id, with the account's id in its body. With no futures
account it raises ``NoContractAccountError`` after the accounts read alone. A 401 gets the
session hook's renewal and one resend, as every hooked request does; every other failure
raises after exactly one cancel POST. Nothing is logged in place of raising, and every
request is answered by the suite mock.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    FuturesOrder,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    MultipleProductAccountsError,
    NoContractAccountError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock, posts
from tests.futures.fixtures.futures_cancels import (
    REDACTED_CANCEL_URL,
    REFUSAL,
    cancel_url,
    cancelled_order,
)
from tests.futures.fixtures.futures_payloads import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    HEADER,
    ORDER_ID,
    REMOVED,
    SECOND_ACCOUNT_ID,
    SWAP_ACCOUNT_ID,
    account,
    page,
)
from tests.futures.support import (
    assert_not_logged_instead,
    sent_header,
    sent_requests,
    watch_logs,
)
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit


@pytest.fixture
def futures_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


def cancel_posts(http: HttpMock) -> list[tuple[str, str, Any]]:
    return [p for p in posts(http) if "/cancel/" in p[1]]


# One POST to the cancel endpoint, with the account's id; None or the order


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_sends_one_post_with_the_account_id(client: Client, http: HttpMock):
    http.post(cancel_url(), json=cancelled_order())

    client.cancel_futures_order(ORDER_ID)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("POST", cancel_url())]
    assert posts(http) == [("POST", cancel_url(), {"accountId": ACCOUNT_ID})]
    assert sent_header(http, HEADER[0]) == [HEADER[1], HEADER[1]]


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize("reply", [{"json": {}}, {}], ids=["empty-object", "no-body"])
def test_a_cancel_with_an_empty_answer_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(cancel_url(), **reply)

    assert client.cancel_futures_order(ORDER_ID) is None

    assert len(cancel_posts(http)) == 1


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_answered_with_an_order_returns_it(client: Client, http: HttpMock):
    answer = cancelled_order()
    http.post(cancel_url(), json=answer)

    found = client.cancel_futures_order(ORDER_ID)

    assert type(found) is FuturesOrder
    assert (found.orderId, found.orderState, found.raw) == (ORDER_ID, "PENDING_CANCELLED", answer)


# A 2xx answer that isn't an order raises, since the cancel may have been accepted

# Each case: the answer's status and body, then the error's expected cause and reason.
NOT_AN_ORDER: list[Any] = [
    pytest.param(
        200, [], (UnreadableFieldError, r"its reply can't be read: FuturesOrder: "), id="list"
    ),
    pytest.param(
        200,
        {"orderId": "synthetic/id"},
        (UnreadableFieldError, r"its reply can't be read: FuturesOrder\.orderId: "),
        id="unreadable-id",
    ),
    pytest.param(200, {"status": "ok"}, (None, r"its reply holds no orderId$"), id="no-order-id"),
    pytest.param(202, {"orderId": ""}, (None, r"its reply holds no orderId$"), id="empty-order-id"),
]


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize(("status", "answer", "expected"), NOT_AN_ORDER)
def test_a_cancel_answered_with_no_order_raises_after_one_post(
    client: Client,
    http: HttpMock,
    status: int,
    answer: Any,
    expected: tuple[type[Exception] | None, str],
):
    cause, reason = expected
    http.post(cancel_url(), status=status, json=answer)

    with pytest.raises(
        UnexpectedResponseError, match=rf"the cancel may have been accepted, but {reason}"
    ) as caught:
        client.cancel_futures_order(ORDER_ID)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        status,
        answer,
    )
    if cause is None:
        assert error.__cause__ is None
    else:
        assert type(error.__cause__) is cause
    assert len(cancel_posts(http)) == 1


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_answered_with_a_body_that_isnt_json_raises_after_one_post(
    client: Client, http: HttpMock
):
    http.post(cancel_url(), body="not json")

    with pytest.raises(UnexpectedResponseError, match="body is not JSON") as caught:
        client.cancel_futures_order(ORDER_ID)

    error = caught.value
    assert (error.method, error.url, error.status) == ("POST", REDACTED_CANCEL_URL, 200)
    assert len(cancel_posts(http)) == 1


def test_the_cancel_acts_on_the_one_futures_account(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, json=page(account("SWAP", id=SWAP_ACCOUNT_ID), account()))
    http.post(cancel_url(), json={})

    client.cancel_futures_order(ORDER_ID)

    assert posts(http) == [("POST", cancel_url(), {"accountId": ACCOUNT_ID})]


def test_two_futures_accounts_raise_with_no_cancel_sent(client: Client, http: HttpMock):
    http.get(
        ACCOUNTS_URL,
        json=page(account("SWAP", id=SWAP_ACCOUNT_ID), account(), account(id=SECOND_ACCOUNT_ID)),
    )
    http.post(cancel_url(), json={})

    with pytest.raises(MultipleProductAccountsError) as raised:
        client.cancel_futures_order(ORDER_ID)

    assert (raised.value.product, raised.value.listed) == ("futures", 2)
    assert posts(http) == []
    assert len(http.calls) == 1


# The URL is built from the caller's id, never from a reply


@pytest.mark.usefixtures("futures_account")
def test_the_cancel_url_is_built_from_the_trimmed_order_id(client: Client, http: HttpMock):
    other = "f0f0f0f0-0000-4000-8000-0000000000d9"
    http.post(cancel_url(other), json=cancelled_order(other))

    client.cancel_futures_order(f"  {other}\t")

    assert [url for _, url, _ in posts(http)] == [cancel_url(other)]


# A refused or failed cancel raises, after exactly one POST


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize(
    ("status", "headers"),
    [(400, {}), (404, {}), (500, {}), (503, {}), (429, {"Retry-After": "1"})],
    ids=["400", "404", "500", "503", "429"],
)
def test_a_refused_cancel_raises_with_status_and_body(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    status: int,
    headers: dict[str, str],
):
    watch_logs(caplog)
    http.post(cancel_url(), status=status, json=REFUSAL, headers=headers)

    with pytest.raises(RequestRefusedError) as caught:
        client.cancel_futures_order(ORDER_ID)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        status,
        REFUSAL,
    )
    assert len(cancel_posts(http)) == 1
    assert_not_logged_instead(caplog)


@pytest.mark.usefixtures("futures_account")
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
    http.post(cancel_url(), body=raised)

    with pytest.raises(error):
        client.cancel_futures_order(ORDER_ID)

    assert len(cancel_posts(http)) == 1
    assert_not_logged_instead(caplog)


# A 401 gets the session hook's renewal and one resend, and no more


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_answered_401_is_sent_once_more_with_the_renewed_session(
    client: Client, http: HttpMock
):
    http.post(cancel_url(), status=401, json={"detail": "synthetic: expired"})
    http.post(cancel_url(), json=cancelled_order())
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))

    found = client.cancel_futures_order(ORDER_ID)

    assert found is not None
    assert found.orderId == ORDER_ID
    assert cancel_posts(http) == [("POST", cancel_url(), {"accountId": ACCOUNT_ID})] * 2
    first, resent = (c.request for c in http.calls if "/cancel/" in str(c.request.url))
    assert first.headers["Authorization"] != RENEWED_AUTHORIZATION
    assert resent.headers["Authorization"] == RENEWED_AUTHORIZATION


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_answered_401_twice_raises_after_two_posts(client: Client, http: HttpMock):
    http.post(cancel_url(), status=401, json=REFUSAL)
    http.post(cancel_url(), status=401, json=REFUSAL)
    # Answers a third POST, so only the request path's limit keeps it unsent.
    http.post(cancel_url(), json=cancelled_order())
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))

    with pytest.raises(RequestRefusedError) as caught:
        client.cancel_futures_order(ORDER_ID)

    assert (caught.value.status, caught.value.body) == (401, REFUSAL)
    assert len(cancel_posts(http)) == 2


# An order id that can't name one order is refused before any request


@pytest.mark.parametrize(
    ("order_id", "error", "message"),
    [
        (None, TypeError, r"^order_id must be a str, not NoneType$"),
        (7, TypeError, r"^order_id must be a str, not int$"),
        ("", ValueError, r"^order_id is empty after trimming$"),
        ("  \t ", ValueError, r"^order_id is empty after trimming$"),
        ("a/b", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        ("a?b", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        ("a#b", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        ("a,b", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        (".", ValueError, r"^order_id must not be \. or \.\.$"),
        (" .. ", ValueError, r"^order_id must not be \. or \.\.$"),
        ("%2e%2e", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        ("a\\b", ValueError, r"^order_id must not hold any of / \? # , % \\$"),
        ("a\nb", ValueError, r"^order_id must not hold whitespace or a control character$"),
        ("a\tb", ValueError, r"^order_id must not hold whitespace or a control character$"),
        ("a b", ValueError, r"^order_id must not hold whitespace or a control character$"),
        ("a\0b", ValueError, r"^order_id must not hold whitespace or a control character$"),
    ],
    ids=[
        "none",
        "int",
        "empty",
        "blank",
        "slash",
        "query",
        "fragment",
        "comma",
        "dot",
        "dot-dot",
        "encoded-dot-dot",
        "backslash",
        "newline",
        "tab",
        "space",
        "nul",
    ],
)
def test_a_bad_order_id_is_refused_before_any_request(
    client: Client, http: HttpMock, order_id: Any, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.cancel_futures_order(order_id)

    assert http.calls == []


# No futures account raises before any cancel; no empty account id is sent


@pytest.mark.parametrize(
    "accounts",
    [page(), page(account("SWAP", id=SWAP_ACCOUNT_ID))],
    ids=["no-account", "event-contracts-only"],
)
def test_no_futures_account_raises_before_any_cancel(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, accounts: dict[str, Any]
):
    watch_logs(caplog)
    http.get(ACCOUNTS_URL, json=accounts)

    with pytest.raises(NoContractAccountError) as caught:
        client.cancel_futures_order(ORDER_ID)

    error = caught.value
    assert isinstance(error, GreenrobinStocksError)
    assert not isinstance(error, (ValueError, RequestFailedError))
    assert error.product == "futures"
    assert str(error) == (
        "this login has no futures account: open one in Robinhood before trading futures"
    )
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert_not_logged_instead(caplog)


@pytest.mark.parametrize("account_id", [REMOVED, None], ids=["absent", "null"])
def test_a_futures_account_without_an_id_sends_no_cancel(
    client: Client, http: HttpMock, account_id: Any
):
    http.get(ACCOUNTS_URL, json=page(account(id=account_id)))

    with pytest.raises(IncompleteResponseError) as raised:
        client.cancel_futures_order(ORDER_ID)

    assert (raised.value.field, raised.value.subject) == ("id", "futures account")
    assert not isinstance(raised.value, RequestFailedError)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


@pytest.mark.parametrize("account_id", ["synthetic/id", ".."], ids=["slash", "dot-dot"])
def test_a_futures_account_id_that_isnt_a_uuid_sends_no_cancel(
    client: Client, http: HttpMock, account_id: str
):
    http.get(ACCOUNTS_URL, json=page(account(id=account_id)))

    with pytest.raises(UnreadableFieldError, match=r"^FuturesAccount\.id: "):
        client.cancel_futures_order(ORDER_ID)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


def test_a_failed_accounts_read_raises_with_no_cancel(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.cancel_futures_order(ORDER_ID)

    assert cancel_posts(http) == []


# The login guard


def test_a_client_not_logged_in_sends_nothing(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError, match="cancel_futures_order"):
        logged_out_client.cancel_futures_order(ORDER_ID)

    assert http.calls == []
