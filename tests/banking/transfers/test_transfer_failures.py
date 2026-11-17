"""A refused, failed or unanswered transfer raises after one POST (ST-004, #68).

Every failure raises the request path's or the model base's exception after exactly one
POST, without waiting, and the transfer is never sent again. A timeout says the transfer
may have been made. Nothing is logged in place of raising.
"""

import re

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import request
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    assert_no_banking_record,
    only_call,
    transfer,
    watch_logs,
)
from tests.conftest import API, HttpMock
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

READ_URL = f"{API}/user/"


def assert_not_sent_again(client: Client, http: HttpMock) -> None:
    """AC-004-4: the client's next read adds only its own request."""
    http.get(READ_URL, json={"id": "synthetic"})
    before = len(http.calls)

    client._run(request(client._state, "GET", READ_URL))

    added = [(c.request.method, str(c.request.url)) for c in http.calls[before:]]
    assert added == [("GET", READ_URL)]


def assert_one_post(http: HttpMock) -> None:
    call = only_call(http)
    assert (call.request.method, str(call.request.url)) == ("POST", TRANSFERS_URL)


# AC-004-1: a refusal carries Robinhood's status and body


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


# AC-004-2, AC-004-2b: a 5xx or a 429 raises at once, without waiting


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


# AC-004-3: a timeout says the transfer may have been made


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


# AC-004-3b to 3d: a dropped connection or an unreadable reply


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


@pytest.mark.parametrize("reply", [[1], "synthetic", 7], ids=["list", "string", "number"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_json_reply_that_is_not_an_object_raises_naming_bank_transfer(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, reply: object
):
    watch_logs(caplog)
    http.post(TRANSFERS_URL, status=201, json=reply)

    with pytest.raises(
        UnreadableFieldError, match=re.escape("BankTransfer: expected a JSON object")
    ):
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert_one_post(http)
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)
