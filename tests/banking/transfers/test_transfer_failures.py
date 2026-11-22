"""A refused, failed or unanswered transfer raises after one POST (#68).

Every failure raises the request path's exception after exactly one POST, without waiting,
and the transfer is never sent again. A timeout, and a reply that can't be read as a transfer
with an id, say the transfer may have been made. A 401 gets one resend of the same form once
the session is renewed. Nothing is logged in place of raising.
"""

import httpx2
import pytest

from greenrobin_stocks import (
    BankTransfer,
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook, request
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    assert_no_banking_record,
    form,
    only_call,
    transfer,
    transfer_reply,
    watch_logs,
)
from tests.conftest import API, HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

READ_URL = f"{API}/user/"


def assert_not_sent_again(client: Client, http: HttpMock) -> None:
    """The client's next read adds only its own request."""
    http.get(READ_URL, json={"id": "synthetic"})
    before = len(http.calls)

    client._run(request(client._state, "GET", READ_URL))

    added = [(c.request.method, str(c.request.url)) for c in http.calls[before:]]
    assert added == [("GET", READ_URL)]


def assert_one_post(http: HttpMock) -> None:
    call = only_call(http)
    assert (call.request.method, str(call.request.url)) == ("POST", TRANSFERS_URL)


# A refusal carries Robinhood's status and body


@pytest.mark.parametrize("status", [400, 403])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_transfer_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, status: int
):
    watch_logs(caplog)
    body = {"detail": "synthetic refusal"}
    http.post(TRANSFERS_URL, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert (raised.value.status, raised.value.body) == (status, body)
    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


# A 5xx or a 429 raises at once, without waiting


@pytest.mark.parametrize(
    ("status", "headers"),
    [(500, {}), (503, {"Retry-After": "1"}), (429, {"Retry-After": "1"})],
    ids=["500", "503", "429"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_server_error_or_rate_limit_raises_after_one_post_without_waiting(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    caplog: pytest.LogCaptureFixture,
    name: str,
    status: int,
    headers: dict[str, str],
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, status=status, json={"detail": "synthetic"}, headers=headers)

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert raised.value.status == status
    assert harness_run.clock.waits == []
    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


# A timeout says the transfer may have been made


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_timed_out_transfer_raises_the_warning_with_no_status_body_or_chain(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        None,
        None,
    )
    assert str(error) == (
        f"Timed out: POST {TRANSFERS_URL}: the transfer may have been made: "
        "read the bank transfers before trying again"
    )
    assert error.args == (str(error),)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


# A dropped connection or an unreadable reply


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_dropped_connection_raises_after_one_post(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, body=httpx2.RemoteProtocolError("synthetic"))

    with pytest.raises(ConnectionFailedError):
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_that_is_not_json_raises_after_one_post(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, status=201, body="not json")

    with pytest.raises(UnexpectedResponseError):
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


# A reply that can't be read as a transfer with an id is a request failure: the transfer
# may have been made

MAY_HAVE_BEEN_MADE = "the transfer may have been made: read the bank transfers before trying again"


def assert_unreadable_reply(
    error: UnexpectedResponseError, reply: object, reason: str, http: HttpMock
) -> None:
    """The reply as ``body``, its status, the reason and the warning; one POST."""
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        201,
        reply,
    )
    assert str(error) == (
        f"Unexpected answer: POST {TRANSFERS_URL}, status 201: the reply can't be read "
        f"as a BankTransfer ({reason}); {MAY_HAVE_BEEN_MADE}"
    )
    assert_one_post(http)


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ([1], "BankTransfer: expected a JSON object"),
        ("synthetic", "BankTransfer: expected a JSON object"),
        (7, "BankTransfer: expected a JSON object"),
        (transfer_reply(amount="abc"), "BankTransfer.amount: expected a decimal number"),
    ],
    ids=["list", "string", "number", "unreadable-amount"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_unreadable_reply_is_a_request_failure_saying_the_transfer_may_have_been_made(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    reply: object,
    reason: str,
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert_unreadable_reply(raised.value, reply, reason, http)
    assert isinstance(raised.value.__cause__, UnreadableFieldError)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"detail": "synthetic"},
        {k: v for k, v in transfer_reply().items() if k != "id"},
        transfer_reply(id=""),
    ],
    ids=["empty-object", "detail", "transfer-without-id", "empty-id"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_with_no_id_is_a_request_failure_saying_the_transfer_may_have_been_made(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    reply: dict[str, object],
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert_unreadable_reply(raised.value, reply, "it has no id", http)
    assert raised.value.__cause__ is None
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


# A 401 to the POST gets one resend of the same form, ref_id included


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_answered_401_is_resent_once_with_the_same_form(
    client: Client, http: HttpMock, name: str
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.post(TRANSFERS_URL, status=401, json={"detail": "synthetic"})
    http.post(TRANSFERS_URL, status=201, json=transfer_reply())

    result = transfer(client, name, RELATIONSHIP_URL, "100")

    posts = [call for call in http.calls if call.request.method == "POST"]
    assert len(posts) == 2
    first, second = (form(post) for post in posts)
    assert first == second
    assert first["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert posts[1].request.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert isinstance(result, BankTransfer)
