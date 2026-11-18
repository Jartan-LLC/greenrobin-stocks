"""Futures cancel-one (ST-002, #84) on both clients: one POST from the order id, never resent.

The cancel resolves the login's futures account, then sends one POST to the finding's
``#### cancel one`` endpoint, built from the caller's order id, with the account's id in
its body. With no futures account it raises ``NoContractAccountError`` after the accounts
read alone. Every failure raises after exactly one cancel POST; nothing is logged in place
of raising, and every request is answered by the suite mock.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    FuturesOrder,
    GreenrobinStocksError,
    LoginRequiredError,
    NoContractAccountError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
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

pytestmark = pytest.mark.unit


@pytest.fixture
def futures_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


def cancel_posts(http: HttpMock) -> list[tuple[str, str, Any]]:
    return [p for p in posts(http) if "/cancel/" in p[1]]


# AC-002-1: one POST to the cancel endpoint, with the account's id; None or the order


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


@pytest.mark.usefixtures("futures_account")
def test_a_cancel_answered_with_a_list_raises_after_one_post(client: Client, http: HttpMock):
    http.post(cancel_url(), json=[])

    with pytest.raises(UnreadableFieldError, match=r"^FuturesOrder: "):
        client.cancel_futures_order(ORDER_ID)

    assert len(cancel_posts(http)) == 1


def test_the_cancel_acts_on_the_first_futures_account(client: Client, http: HttpMock):
    http.get(
        ACCOUNTS_URL,
        json=page(
            account("SWAP", id=SWAP_ACCOUNT_ID),
            account(),
            account(id=SECOND_ACCOUNT_ID),
        ),
    )
    http.post(cancel_url(), json={})

    client.cancel_futures_order(ORDER_ID)

    assert posts(http) == [("POST", cancel_url(), {"accountId": ACCOUNT_ID})]


# AC-002-3b: the URL is built from the caller's id, never from a reply


@pytest.mark.usefixtures("futures_account")
def test_the_cancel_url_is_built_from_the_trimmed_order_id(client: Client, http: HttpMock):
    other = "f0f0f0f0-0000-4000-8000-0000000000d9"
    http.post(cancel_url(other), json=cancelled_order(other))

    client.cancel_futures_order(f"  {other}\t")

    assert [url for _, url, _ in posts(http)] == [cancel_url(other)]


# AC-002-1b, AC-002-1c: a refused or failed cancel raises, after exactly one POST


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize("status", [400, 404, 500, 503])
def test_a_refused_cancel_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, status: int
):
    watch_logs(caplog)
    http.post(cancel_url(), status=status, json=REFUSAL)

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


# AC-002-1d: an order id that can't name one order is refused before any request


@pytest.mark.parametrize(
    ("order_id", "error", "message"),
    [
        (None, TypeError, r"^order_id must be a str, not NoneType$"),
        (7, TypeError, r"^order_id must be a str, not int$"),
        ("", ValueError, r"^order_id is empty after trimming$"),
        ("  \t ", ValueError, r"^order_id is empty after trimming$"),
        ("a/b", ValueError, r"^order_id must not hold any of / \? #$"),
        ("a?b", ValueError, r"^order_id must not hold any of / \? #$"),
        ("a#b", ValueError, r"^order_id must not hold any of / \? #$"),
        (".", ValueError, r"^order_id must not be \. or \.\.$"),
        (" .. ", ValueError, r"^order_id must not be \. or \.\.$"),
    ],
    ids=["none", "int", "empty", "blank", "slash", "query", "fragment", "dot", "dot-dot"],
)
def test_a_bad_order_id_is_refused_before_any_request(
    client: Client, http: HttpMock, order_id: Any, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.cancel_futures_order(order_id)

    assert http.calls == []


# AC-002-2: no futures account raises before any cancel; no empty account id is sent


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

    with pytest.raises(UnexpectedResponseError, match="the futures account has no id"):
        client.cancel_futures_order(ORDER_ID)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


def test_a_failed_accounts_read_raises_with_no_cancel(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.cancel_futures_order(ORDER_ID)

    assert cancel_posts(http) == []


# AC-002-4: the login guard


def test_a_client_not_logged_in_sends_nothing(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError, match="cancel_futures_order"):
        logged_out_client.cancel_futures_order(ORDER_ID)

    assert http.calls == []
