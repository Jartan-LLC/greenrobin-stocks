"""A refused, failed or unanswered transfer raises after one POST (#68).

Every failure raises the request path's exception after exactly one POST, without waiting,
and the transfer is never sent again. A failure once the POST reached Robinhood, other than a
4xx refusal, carries a note saying the transfer may have been made, and a reply that can't be
read as a transfer with an id says so in its message. A 401 gets one resend of the same form
once the session is renewed. Nothing is logged in place of raising.
"""

import httpx2
import pytest

from greenrobin_stocks import (
    BankTransfer,
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook, request
from greenrobin_stocks._sessions.wire import TOKEN_URL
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
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, raising, renew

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


# A failure of the POST once it reached Robinhood carries a note: the transfer may have been
# made. A 4xx refusal, a failure before the connection was made, and a failure of another
# request carry none.

MADE_NOTE = "The transfer may have been made: read the bank transfers before trying again."


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_timed_out_transfer_raises_the_request_paths_exception_with_no_status_body_or_chain(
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
    assert str(error) == f"Timed out: POST {TRANSFERS_URL}: ReadTimeout"
    assert error.args == (str(error),)
    assert error.__notes__ == [MADE_NOTE]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


SENT_FAILURES = [
    ("500", {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
    ("502", {"status": 502, "body": "synthetic gateway page"}, RequestRefusedError),
    (
        "503",
        {"status": 503, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    ("dropped", {"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError),
    ("read-error", {"body": httpx2.ReadError("synthetic")}, ConnectionFailedError),
    ("write-timeout", {"body": httpx2.WriteTimeout("synthetic")}, RequestTimeoutError),
    ("not-json-201", {"status": 201, "body": "not json"}, UnexpectedResponseError),
]
UNNOTED_FAILURES = [
    ("400", {"status": 400, "json": {"detail": "synthetic"}}, RequestRefusedError),
    (
        "429",
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    ("refused", {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ("connect-timeout", {"body": httpx2.ConnectTimeout("synthetic")}, RequestTimeoutError),
]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


@pytest.mark.parametrize(
    ("reply", "kind"), [(r, k) for _, r, k in SENT_FAILURES], ids=[i for i, _, _ in SENT_FAILURES]
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_failure_after_the_post_was_sent_says_the_transfer_may_have_been_made(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    reply: dict[str, object],
    kind: type[RequestFailedError],
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(kind) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert type(raised.value) is kind
    assert notes(raised.value) == [MADE_NOTE]
    assert "may have been made" not in str(raised.value)
    assert (raised.value.method, raised.value.url) == ("POST", TRANSFERS_URL)
    assert raised.value.__cause__ is None
    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize(
    ("reply", "kind"),
    [(r, k) for _, r, k in UNNOTED_FAILURES],
    ids=[i for i, _, _ in UNNOTED_FAILURES],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_4xx_refusal_or_a_failure_before_connecting_carries_no_note(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    reply: dict[str, object],
    kind: type[RequestFailedError],
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(kind) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert type(raised.value) is kind
    assert notes(raised.value) == []
    assert_one_post(http)
    assert_no_banking_record(caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_session_renewal_failing_before_the_post_carries_no_note(
    client: Client, http: HttpMock, name: str
):
    renewal = RetryLaterError(method="POST", url=TOKEN_URL, status=503, body={"detail": "x"})
    install_session_hook(client._state, RecordingHook(http, before=raising(renewal)))

    with pytest.raises(RetryLaterError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert raised.value is renewal
    assert notes(raised.value) == []
    assert http.calls == []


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
