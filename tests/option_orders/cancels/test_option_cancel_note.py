"""A single option cancel's failure carries the cancel note once its POST may have been taken.

``cancel_option_order``'s POST runs inside ``noting_outcome``: a 5xx, a 3xx redirect left
unfollowed, a timeout, a dropped connection, a 408 or a 409 after sending carries the note that the
cancel may have been accepted. Any other 4xx refusal, or a failure before the POST was sent,
carries none. An unreadable success reply ends its message with the same outcome and carries no
second, duplicate note. Cancel-all's own cancels keep the bare send, so its ``CancelAllError``'s
cause carries no cancel note.
"""

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.option_orders.history.fixtures import (
    OPTION_ORDERS_URL,
    ORDER_CANCEL_URL,
    ORDER_ID,
    account_query,
    cancel_request,
    open_order,
    page,
    register_listing,
    requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

CANCEL_NOTE = (
    "The cancel may have been accepted, so read the order back before cancelling it again."
)
# Failures of the POST once it was sent, each with the kind it raises.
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
        {"status": 400, "json": {"detail": "This order can't be cancelled."}},
        RequestRefusedError,
        id="400",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
def test_a_failure_after_sending_carries_the_cancel_note(
    client: Client, http: HttpMock, reply: dict[str, object], kind: type[Exception]
):
    http.post(ORDER_CANCEL_URL, **reply)

    with pytest.raises(kind) as raised:
        client.cancel_option_order(ORDER_ID)

    assert raised.value.__notes__ == [CANCEL_NOTE]
    assert requests(http) == [cancel_request(ORDER_ID)]


@pytest.mark.parametrize(("reply", "kind"), NOT_TAKEN)
def test_a_refusal_or_a_failure_before_sending_carries_no_note(
    client: Client, http: HttpMock, reply: dict[str, object], kind: type[Exception]
):
    http.post(ORDER_CANCEL_URL, **reply)

    with pytest.raises(kind) as raised:
        client.cancel_option_order(ORDER_ID)

    assert not hasattr(raised.value, "__notes__")
    assert requests(http) == [cancel_request(ORDER_ID)]


def test_an_unreadable_success_reply_ends_with_the_outcome_and_carries_no_note(
    client: Client, http: HttpMock
):
    http.post(ORDER_CANCEL_URL, json={"detail": "synthetic"})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_option_order(ORDER_ID)

    assert str(raised.value).endswith(
        "; the cancel may have been accepted, so read the order back before cancelling it again; "
        f"{ANSWER_CLAUSE}"
    )
    assert not hasattr(raised.value, "__notes__")


def test_a_cancel_all_cancel_failing_after_sending_carries_no_cancel_note(
    client: Client, http: HttpMock
):
    order = open_order(0)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(order))
    http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", status=502, body="synthetic")

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    cause = raised.value.__cause__
    assert type(cause) is RequestRefusedError
    assert not hasattr(cause, "__notes__")
