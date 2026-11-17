"""Unlinking a bank account by a checked id (ST-003).

Unlink sends one body-less POST to the relationship's ``unlink/`` path and returns the
record Robinhood sends back as a ``BankAccount``, or ``None``. A bank id that could change
the request's path is refused before anything is sent, and every failure raises after the
one POST, with no transfer warning.
"""

from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    BankAccount,
    Client,
    LoginRequiredError,
    RequestRefusedError,
    RequestTimeoutError,
)
from tests.banking.transfers.support import (
    BANK_ID_MESSAGE,
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    assert_no_banking_record,
    assert_refused_quietly,
    only_call,
    relationship,
    unlink_url,
    watch_logs,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

FIELDS = ("id", "url", "account", "state", "unlinked_at")


def unlink(client: Client, bank_id: object) -> BankAccount | None:
    """Call ``unlink_bank_account`` with a value the annotation may forbid."""
    method: Any = client.unlink_bank_account
    return method(bank_id)


def assert_one_unlink_post(http: HttpMock) -> None:
    call = only_call(http)
    assert (call.request.method, str(call.request.url)) == ("POST", unlink_url(RELATIONSHIP_ID))
    assert call.request.content == b""
    assert "Content-Type" not in call.request.headers


# AC-003-1: one body-less POST; {} gives a BankAccount with every field absent


def test_unlink_sends_one_body_less_post_and_reads_an_empty_record(client: Client, http: HttpMock):
    http.post(unlink_url(RELATIONSHIP_ID), json={})

    result = client.unlink_bank_account(RELATIONSHIP_ID)

    assert isinstance(result, BankAccount)
    assert [getattr(result, field) for field in FIELDS] == [None] * len(FIELDS)
    assert result.raw == {}
    assert_one_unlink_post(http)


# AC-003-1b, RECORDS: a relationship record in the fixture's shape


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


# AC-003-1c: no record sent back gives None


@pytest.mark.parametrize(
    "reply", [{"status": 204}, {"status": 200, "body": b""}], ids=["204", "empty-200"]
)
def test_unlink_answered_with_no_record_returns_none(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.post(unlink_url(RELATIONSHIP_ID), **reply)

    assert client.unlink_bank_account(RELATIONSHIP_ID) is None

    assert_one_unlink_post(http)


# AC-003-2: a bank id that could change the request's path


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


# AC-003-3, AC-003-3b: failures raise after the one POST, unchanged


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


def test_a_timed_out_unlink_raises_without_the_transfer_warning(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)
    http.post(unlink_url(RELATIONSHIP_ID), body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    assert str(raised.value).endswith(": ReadTimeout")
    assert "may have been made" not in str(raised.value)
    assert_one_unlink_post(http)
    assert_no_banking_record(caplog)


# AC-003-4: the login guard


def test_unlink_on_a_client_not_logged_in_sends_nothing(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError, match="unlink_bank_account"):
        logged_out_client.unlink_bank_account(RELATIONSHIP_ID)

    assert http.calls == []
