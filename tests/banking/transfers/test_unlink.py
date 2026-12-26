"""Unlinking a bank account by a checked id.

Unlink sends one body-less POST to the relationship's ``unlink/`` path and returns the record
Robinhood sends back as a ``BankAccount``, or ``None``. A bank id that could change the request's
path is refused before anything is sent, and every failure raises after the one POST. A failure once
the POST reached Robinhood, except a 4xx refusal other than a 408 or 409, carries a note saying the
account may have been unlinked, and a reply that can't be read as a bank account with an id says so
in its message. An ``AsyncClient`` unlink cancelled once its POST was sent raises ``CancelledError``
with no note.
"""

from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    BankAccount,
    Client,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook
from tests.banking.bank_reads.support import BANK_ID_MESSAGE
from tests.banking.support import assert_refused_quietly, watch_logs
from tests.banking.transfers.support import (
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    SENT_FAILURES,
    UNNOTED_FAILURES,
    assert_no_banking_record,
    assert_not_sent_again,
    cancel_once_sent,
    notes,
    only_call,
    relationship,
    unlink_url,
)
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def unlink(client: Client, bank_id: object) -> BankAccount | None:
    """Call ``unlink_bank_account`` with a value the annotation may forbid."""
    method: Any = client.unlink_bank_account
    return method(bank_id)


def assert_one_unlink_post(http: HttpMock) -> None:
    call = only_call(http)
    assert (call.request.method, str(call.request.url)) == ("POST", unlink_url(RELATIONSHIP_ID))
    assert call.request.content == b""
    assert "Content-Type" not in call.request.headers


# One body-less POST; a relationship record in the fixture's shape


def test_unlink_reads_the_relationship_record_robinhood_sends_back(client: Client, http: HttpMock):
    record = relationship()
    record["unlinked_at"] = "2026-11-17T00:00:00.000000Z"
    record["state"] = "unlinked"
    http.post(unlink_url(RELATIONSHIP_ID), json=record)

    result = client.unlink_bank_account(RELATIONSHIP_ID)

    assert isinstance(result, BankAccount)
    assert result.id == RELATIONSHIP_ID
    assert result.url == RELATIONSHIP_URL
    assert result.account == record["account"]
    assert result.state == "unlinked"
    # An aware datetime never equals a naive one, so this also proves it is aware.
    assert result.unlinked_at == datetime(2026, 11, 17, tzinfo=UTC)
    assert result.raw["bank_account_type"] == record["bank_account_type"]
    assert result.raw == record
    assert_one_unlink_post(http)


# A reply that can't be read as a bank account with an id is a request failure: the account
# may have been unlinked

MAY_HAVE_BEEN_UNLINKED = (
    "the account may have been unlinked: read the linked bank accounts before trying again"
)


def unlinked_record(**overrides: object) -> dict[str, object]:
    """The fixture's relationship with ``overrides`` applied."""
    record = relationship()
    record.update(overrides)
    return record


# The error's URL, with the id redacted as every request error redacts it.
REDACTED_UNLINK_URL = unlink_url("{id}")


def unreadable_unlink(client: Client, http: HttpMock, reply: object) -> UnexpectedResponseError:
    """Unlink answered with ``reply``; return the error, after checking what it carries."""
    http.post(unlink_url(RELATIONSHIP_ID), status=200, json=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_UNLINK_URL,
        200,
        reply,
    )
    assert_one_unlink_post(http)
    return error


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ([1], "BankAccount: expected a JSON object"),
        ("synthetic", "BankAccount: expected a JSON object"),
        (7, "BankAccount: expected a JSON object"),
        (
            unlinked_record(unlinked_at="x"),
            "BankAccount.unlinked_at: expected a timestamp with a time zone",
        ),
    ],
    ids=["list", "string", "number", "unreadable-unlinked-at"],
)
def test_an_unreadable_unlink_reply_is_a_request_failure_saying_it_may_have_been_unlinked(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, reply: object, reason: str
):
    watch_logs(caplog)

    error = unreadable_unlink(client, http, reply)

    assert str(error) == (
        f"unexpected answer: POST {REDACTED_UNLINK_URL}, status 200: the reply "
        f"can't be read as a BankAccount ({reason}); {ANSWER_CLAUSE}; {MAY_HAVE_BEEN_UNLINKED}"
    )
    assert isinstance(error.__cause__, UnreadableFieldError)
    assert_no_banking_record(caplog)


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"detail": "synthetic"},
        {k: v for k, v in relationship().items() if k != "id"},
        unlinked_record(id=""),
    ],
    ids=["empty-object", "detail", "record-without-id", "empty-id"],
)
def test_an_unlink_reply_with_no_id_is_a_request_failure_saying_it_may_have_been_unlinked(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, reply: dict[str, object]
):
    watch_logs(caplog)

    error = unreadable_unlink(client, http, reply)

    assert str(error) == (
        f"unexpected answer: POST {REDACTED_UNLINK_URL}, status 200: the reply "
        f"can't be read as a BankAccount (it has no id); {ANSWER_CLAUSE}; "
        f"{MAY_HAVE_BEEN_UNLINKED}"
    )
    assert error.__cause__ is None
    assert_no_banking_record(caplog)


@pytest.mark.parametrize(
    "reply", [{"status": 204}, {"status": 200, "body": b""}], ids=["204", "empty-200"]
)
def test_unlink_answered_with_no_record_returns_none(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.post(unlink_url(RELATIONSHIP_ID), **reply)

    assert client.unlink_bank_account(RELATIONSHIP_ID) is None

    assert_one_unlink_post(http)


# A bank id that could change the request's path


@pytest.mark.parametrize(
    "bank_id",
    ["", RELATIONSHIP_URL, "../transfers", "ab/cd", "ab?x=1", "ab cd", "%2F", "ab\n"],
    ids=repr,
)
def test_a_bank_id_of_anything_but_letters_digits_and_hyphens_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, bank_id: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        unlink(client, bank_id)

    assert str(raised.value) == BANK_ID_MESSAGE
    assert raised.value.args == (BANK_ID_MESSAGE,)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("bank_id", [None, 7], ids=repr)
def test_a_bank_id_that_is_not_a_str_is_refused_with_type_error(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, bank_id: object
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=r"^bank_id must be a str") as raised:
        unlink(client, bank_id)

    assert type(bank_id).__name__ in str(raised.value)
    assert_refused_quietly(raised.value, http, caplog)


# Failures raise after the one POST


def test_a_refused_unlink_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)
    body = {"detail": "synthetic"}
    http.post(unlink_url(RELATIONSHIP_ID), status=404, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    assert (raised.value.status, raised.value.body) == (404, body)
    assert_one_unlink_post(http)
    assert_no_banking_record(caplog)


UNLINKED_NOTE = (
    "The account may have been unlinked: read the linked bank accounts before trying again."
)


SENT_UNLINK_FAILURES = [
    *SENT_FAILURES,
    ("read-timeout", {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError),
]


@pytest.mark.parametrize(
    ("reply", "kind"),
    [(r, k) for _, r, k in SENT_UNLINK_FAILURES],
    ids=[i for i, _, _ in SENT_UNLINK_FAILURES],
)
def test_a_failure_after_the_unlink_post_was_sent_says_it_may_have_been_unlinked(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, object],
    kind: type[RequestFailedError],
):
    watch_logs(caplog)
    http.post(unlink_url(RELATIONSHIP_ID), **reply)

    with pytest.raises(kind) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    assert type(raised.value) is kind
    assert notes(raised.value) == [UNLINKED_NOTE]
    assert "may have been" not in str(raised.value)
    assert harness_run.clock.waits == []
    assert_one_unlink_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize(
    ("reply", "kind"),
    [(r, k) for _, r, k in UNNOTED_FAILURES],
    ids=[i for i, _, _ in UNNOTED_FAILURES],
)
def test_an_unlink_refused_with_a_4xx_or_never_connected_carries_no_note(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, object],
    kind: type[RequestFailedError],
):
    watch_logs(caplog)
    http.post(unlink_url(RELATIONSHIP_ID), **reply)

    with pytest.raises(kind) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    assert type(raised.value) is kind
    assert notes(raised.value) == []
    assert harness_run.clock.waits == []
    assert_one_unlink_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


def test_an_async_unlink_cancelled_once_its_post_was_sent_raises_with_no_note():
    error, received = cancel_once_sent(lambda c: c.unlink_bank_account(RELATIONSHIP_ID))

    assert notes(error) == []
    assert [(r.method, str(r.url)) for r in received] == [("POST", unlink_url(RELATIONSHIP_ID))]


def test_an_unlink_answered_401_is_resent_once_with_no_body(client: Client, http: HttpMock):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    http.post(unlink_url(RELATIONSHIP_ID), status=401, json={"detail": "synthetic"})
    http.post(unlink_url(RELATIONSHIP_ID), json=relationship())

    result = client.unlink_bank_account(RELATIONSHIP_ID)

    assert [(c.request.method, str(c.request.url)) for c in http.calls] == [
        ("POST", unlink_url(RELATIONSHIP_ID))
    ] * 2
    assert [c.request.content for c in http.calls] == [b"", b""]
    assert http.calls[1].request.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert isinstance(result, BankAccount)


def test_unlink_on_a_client_not_logged_in_sends_nothing(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError, match="unlink_bank_account"):
        logged_out_client.unlink_bank_account(RELATIONSHIP_ID)

    assert http.calls == []
