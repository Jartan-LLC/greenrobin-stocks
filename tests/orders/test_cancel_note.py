"""Every single cancel's failure carries the cancel note once its POST may have been taken.

``cancel_stock_order``, ``cancel_crypto_order`` and ``cancel_futures_order`` send their POST
through ``_orders.cancels.noted_cancel``, as ``cancel_option_order`` does, and
``cancel_crypto_api_order`` through its own noted send step: a 5xx, a 3xx redirect left
unfollowed, a timeout, a dropped connection, a 408 or a 409 after sending carries the note that
the cancel may have been accepted, after exactly one POST. Any other 4xx refusal, the official
API's 401 included, or a failure before the POST was sent, carries none. An unreadable success
reply ends its message with the same outcome and carries no second, duplicate note.
Cancel-all's cancels carry none in any area, since the run counts their failures.
"""

from collections.abc import Callable
from dataclasses import dataclass

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    CryptoApiKeysRefusedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.entries import CANCEL_OUTCOME
from tests.conftest import HttpMock, posts
from tests.crypto import support as crypto
from tests.crypto_trading_api import orders_support as api
from tests.futures.fixtures.futures_cancels import cancel_url as futures_cancel_url
from tests.futures.fixtures.futures_payloads import (
    ACCOUNTS_URL as FUTURES_ACCOUNTS_URL,
    ORDER_ID as FUTURES_ORDER_ID,
    account as futures_account,
    page as futures_page,
)
from tests.stock_orders.cancels import support as stock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

CANCEL_NOTE = (
    "The cancel may have been accepted, so read the order back before cancelling it again."
)
STOCK_ORDER_ID = "5a0c0000-0000-4000-8000-0000000000a1"


@dataclass(frozen=True)
class Cancel:
    """One area's single cancel: the URL its POST goes to, what it reads first, and the call."""

    url: str
    prepare: Callable[[HttpMock], None]
    call: Callable[[Client], object]


def _nothing_first(http: HttpMock) -> None:
    del http


def _futures_account_first(http: HttpMock) -> None:
    http.get(FUTURES_ACCOUNTS_URL, json=futures_page(futures_account()))


def _api_cancel_url(order_id: str) -> str:
    return f"{api.ORDERS_URL}{order_id}/cancel/"


def _api_reads_first(http: HttpMock) -> None:
    """Answer the account read and the order read the official cancel sends before its POST."""
    api.serve_account(http)
    http.get(f"{api.ORDERS_URL}{api.ORDER_ID}/", query=api.ON_ACCOUNT, json=api.order())


API_CANCEL = Cancel(
    _api_cancel_url(api.ORDER_ID),
    _api_reads_first,
    lambda client: api.keyed(client).cancel_crypto_api_order(api.ORDER_ID),
)
CANCELS = [
    pytest.param(
        Cancel(
            stock.cancel_url(STOCK_ORDER_ID),
            _nothing_first,
            lambda client: client.cancel_stock_order(STOCK_ORDER_ID),
        ),
        id="stock",
    ),
    pytest.param(
        Cancel(
            crypto.order_cancel_url(crypto.ORDER_ID_A),
            _nothing_first,
            lambda client: client.cancel_crypto_order(crypto.ORDER_ID_A),
        ),
        id="crypto",
    ),
    pytest.param(
        Cancel(
            futures_cancel_url(FUTURES_ORDER_ID),
            _futures_account_first,
            lambda client: client.cancel_futures_order(FUTURES_ORDER_ID),
        ),
        id="futures",
    ),
    pytest.param(API_CANCEL, id="api"),
]
# Failures of the POST once it was sent, each with the kind it raises.
SENT_FAILURES = [
    pytest.param({"status": 500, "body": "synthetic server error"}, RequestRefusedError, id="500"),
    pytest.param({"status": 502, "body": "synthetic gateway page"}, RequestRefusedError, id="502"),
    pytest.param(
        {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="read-timeout"
    ),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")},
        ConnectionFailedError,
        id="dropped-connection",
    ),
    pytest.param({"status": 408, "json": {"detail": "synthetic"}}, RequestRefusedError, id="408"),
    pytest.param({"status": 409, "json": {"detail": "synthetic"}}, RequestRefusedError, id="409"),
    # A POST is never redirected off Robinhood, so this 307 is left unfollowed and refused.
    pytest.param(
        {"status": 307, "headers": {"Location": "https://example.com/elsewhere"}},
        RequestRefusedError,
        id="307-unfollowed",
    ),
]
# A refusal, and a failure before the POST was sent.
NOT_TAKEN = [
    pytest.param(
        {"status": 400, "json": {"detail": "Synthetic: this order can't be cancelled."}},
        RequestRefusedError,
        id="400",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


def post_urls(http: HttpMock) -> list[str]:
    """The URL of each POST sent, in order."""
    return [url for _, url, _ in posts(http)]


@pytest.mark.parametrize("cancel", CANCELS)
@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
def test_a_failure_after_sending_carries_the_cancel_note_once_after_one_post(
    client: Client,
    http: HttpMock,
    cancel: Cancel,
    reply: dict[str, object],
    kind: type[Exception],
):
    cancel.prepare(http)
    http.post(cancel.url, **reply)

    with pytest.raises(kind) as raised:
        cancel.call(client)

    assert raised.value.__notes__ == [CANCEL_NOTE]
    assert post_urls(http) == [cancel.url]


@pytest.mark.parametrize("cancel", CANCELS)
@pytest.mark.parametrize(("reply", "kind"), NOT_TAKEN)
def test_a_refusal_or_a_failure_before_sending_carries_no_note(
    client: Client,
    http: HttpMock,
    cancel: Cancel,
    reply: dict[str, object],
    kind: type[Exception],
):
    cancel.prepare(http)
    http.post(cancel.url, **reply)

    with pytest.raises(kind) as raised:
        cancel.call(client)

    assert not hasattr(raised.value, "__notes__")
    assert post_urls(http) == [cancel.url]


@pytest.mark.parametrize("cancel", CANCELS)
def test_an_unreadable_success_reply_ends_with_the_outcome_and_carries_no_note(
    client: Client, http: HttpMock, cancel: Cancel
):
    cancel.prepare(http)
    http.post(cancel.url, json={"detail": "synthetic"})

    with pytest.raises(UnexpectedResponseError) as raised:
        cancel.call(client)

    assert str(raised.value).endswith(f"; {ANSWER_CLAUSE}; {CANCEL_OUTCOME}")
    assert not hasattr(raised.value, "__notes__")
    assert post_urls(http) == [cancel.url]


def test_the_official_cancel_answered_401_carries_no_note(client: Client, http: HttpMock):
    _api_reads_first(http)
    http.post(API_CANCEL.url, status=401, body="Synthetic: the API key wasn't found.")

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        API_CANCEL.call(client)

    assert raised.value.status == 401
    assert not hasattr(raised.value, "__notes__")
    assert post_urls(http) == [API_CANCEL.url]


def test_the_official_cancels_non_json_success_reply_has_no_note_and_its_cause_has_the_note(
    client: Client, http: HttpMock
):
    _api_reads_first(http)
    http.post(
        API_CANCEL.url,
        body="<html><body>Synthetic maintenance</body></html>",
        headers={"Content-Type": "text/html"},
    )

    with pytest.raises(UnexpectedResponseError) as raised:
        API_CANCEL.call(client)

    assert str(raised.value).endswith(f"; {ANSWER_CLAUSE}; {CANCEL_OUTCOME}")
    assert not hasattr(raised.value, "__notes__")
    assert isinstance(raised.value.__cause__, UnexpectedResponseError)
    assert raised.value.__cause__.__notes__ == [CANCEL_NOTE]
    assert post_urls(http) == [API_CANCEL.url]


def test_the_official_cancel_alls_failed_cancel_carries_no_note(client: Client, http: HttpMock):
    api.serve_account(http)
    http.get(
        api.ORDERS_URL,
        query=api.ON_ACCOUNT,
        json=api.page([api.order(id="A"), api.order(id="B")]),
    )
    http.post(_api_cancel_url("A"), status=500, body="synthetic server error")
    http.post(_api_cancel_url("B"), json="synthetic")

    with pytest.raises(CancelAllError) as raised:
        api.keyed(client).cancel_all_crypto_api_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (("B",), ("A",))
    cause = raised.value.__cause__
    assert isinstance(cause, RequestRefusedError)
    assert cause.status == 500
    assert not hasattr(cause, "__notes__")
    assert post_urls(http) == [_api_cancel_url("A"), _api_cancel_url("B")]
