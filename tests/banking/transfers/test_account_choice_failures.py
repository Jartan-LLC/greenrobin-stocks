"""The plain transfer's amount and failure cases again, with an account number given.

With the listed individual account's number, an accepted amount is sent after the listing,
a refused one sends nothing, not even the listing, and a POST that fails raises the plain
transfer's exception after exactly one POST, with the plain transfer's note or warning. A
listing that fails raises the request path's own exception, with no note or warning, and
nothing is POSTed.
"""

import decimal
import re

import httpx2
import pytest

from greenrobin_stocks import (
    BankTransfer,
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._banking._transfers.routines import TRANSFER_OUTCOME
from greenrobin_stocks._request import install_session_hook
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    LISTING_GET,
    register_listing,
    requests_sent,
    transfer_with_account,
)
from tests.banking.transfers.support import (
    PLACES_MESSAGE,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    ZERO_MESSAGE,
    assert_no_banking_record,
    form,
    transfer_reply,
    watch_logs,
)
from tests.banking.transfers.test_transfer_checks import NOT_POSITIVE, TOO_PRECISE
from tests.banking.transfers.test_transfer_failures import assert_not_sent_again
from tests.banking.transfers.test_transfer_requests import ACCEPTED
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

POST = ("POST", TRANSFERS_URL)


def send(client: Client, name: str, amount: object = "100") -> object:
    """The transfer ``name`` with the listed individual account's number."""
    return transfer_with_account(client, name, RELATIONSHIP_URL, amount, INDIVIDUAL_NUMBER)


@pytest.mark.parametrize(("amount", "expected"), ACCEPTED, ids=[e for _, e in ACCEPTED])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_accepted_amount_is_sent_as_its_plain_string_after_the_listing(
    client: Client, http: HttpMock, name: str, amount: object, expected: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    send(client, name, amount)

    assert requests_sent(http) == [LISTING_GET, POST]
    body = form(http.calls[1])
    assert (body["amount"], body["account_id"]) == (expected, INDIVIDUAL_NUMBER)


@pytest.mark.parametrize(
    ("amount", "error", "message"),
    [
        (100.0, TypeError, r"^amount "),
        (True, TypeError, r"^amount "),
        ("abc", ValueError, r"^amount must be a finite decimal number"),
        ("NaN", ValueError, r"^amount must be a finite decimal number"),
        *((a, ValueError, f"^{re.escape(ZERO_MESSAGE)}$") for a in NOT_POSITIVE),
        *((a, ValueError, f"^{re.escape(PLACES_MESSAGE)}$") for a in TOO_PRECISE),
    ],
    ids=repr,
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_amount_sends_nothing_with_an_account_given(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    name: str,
    amount: object,
    error: type[Exception],
    message: str,
):
    register_listing(http)

    with pytest.raises(error, match=message):
        send(client, name, amount)

    assert http.calls == []


@pytest.mark.parametrize("amount", TOO_PRECISE + NOT_POSITIVE, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_amount_checks_answer_the_same_under_a_small_caller_context_with_an_account(
    client: Client, http: HttpMock, name: str, amount: object
):
    caller = decimal.Context(prec=3, rounding=decimal.ROUND_UP, traps=[decimal.Inexact])
    caller.traps[decimal.InvalidOperation] = False
    expected = (PLACES_MESSAGE,) if amount in TOO_PRECISE else (ZERO_MESSAGE,)

    with decimal.localcontext(caller), pytest.raises(ValueError) as raised:  # noqa: PT011
        send(client, name, amount)

    assert raised.value.args == expected
    assert http.calls == []


# A failed POST raises after exactly one POST, after the listing. A failure once the POST
# reached Robinhood carries the transfer note, a 4xx refusal none; a success reply that
# can't be read as a transfer says it in its message

POST_FAILURES = [
    ("400", {"status": 400, "json": {"detail": "synthetic refusal"}}, RequestRefusedError),
    ("403", {"status": 403, "json": {"detail": "synthetic refusal"}}, RequestRefusedError),
    ("500", {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
    (
        "503",
        {"status": 503, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    (
        "429",
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    ("dropped", {"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError),
    ("text-201", {"status": 201, "body": "not json"}, UnexpectedResponseError),
    ("list-201", {"status": 201, "json": [1]}, UnexpectedResponseError),
]
WARNED = {"list-201"}
NOTED = {"500", "503", "dropped", "text-201"}
TRANSFER_NOTE = "The transfer may have been made: read the bank transfers before trying again."


@pytest.mark.parametrize(
    ("reply", "error", "warned", "noted"),
    [(r, e, i in WARNED, i in NOTED) for i, r, e in POST_FAILURES],
    ids=[i for i, _, _ in POST_FAILURES],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_failed_post_raises_after_the_listing_and_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    caplog: pytest.LogCaptureFixture,
    name: str,
    reply: dict[str, object],
    error: type[Exception],
    warned: bool,
    noted: bool,
):
    watch_logs(caplog)
    register_listing(http)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(error) as raised:
        send(client, name)

    assert type(raised.value) is error
    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == reply["status"]
        assert raised.value.body == reply["json"]
    assert (TRANSFER_OUTCOME in str(raised.value)) is warned
    assert getattr(raised.value, "__notes__", []) == ([TRANSFER_NOTE] if noted else [])
    assert harness_run.clock.waits == []
    assert requests_sent(http) == [LISTING_GET, POST]
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_timed_out_post_raises_with_the_note_after_the_listing_and_one_post(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    register_listing(http)
    http.post(TRANSFERS_URL, body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError) as raised:
        send(client, name)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        None,
        None,
    )
    assert str(error) == f"Timed out: POST {TRANSFERS_URL}: ReadTimeout"
    assert error.__notes__ == [TRANSFER_NOTE]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert requests_sent(http) == [LISTING_GET, POST]
    assert_no_banking_record(caplog)
    assert_not_sent_again(client, http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_post_answered_401_is_resent_once_with_the_same_form_account_id_included(
    client: Client, http: HttpMock, name: str
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    register_listing(http)
    http.post(TRANSFERS_URL, status=401, json={"detail": "synthetic"})
    http.post(TRANSFERS_URL, status=201, json=transfer_reply())

    result = send(client, name)

    assert requests_sent(http) == [LISTING_GET, POST, POST]
    first, second = (form(call) for call in http.calls[1:])
    assert first == second
    assert first["account_id"] == INDIVIDUAL_NUMBER
    assert http.calls[2].request.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert isinstance(result, BankTransfer)


# A listing that fails raises the request path's own exception, and nothing is POSTed


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listing_answered_500_raises_unchanged_and_nothing_is_posted(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, status=500, json={"detail": "synthetic"})
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(RequestRefusedError) as raised:
        send(client, name)

    assert (raised.value.status, raised.value.method) == (500, "GET")
    assert TRANSFER_OUTCOME not in str(raised.value)
    assert not hasattr(raised.value, "__notes__")
    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_timed_out_listing_raises_without_the_transfer_warning_and_nothing_is_posted(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, body=httpx2.ReadTimeout("synthetic timeout"))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(RequestTimeoutError) as raised:
        send(client, name)

    assert raised.value.method == "GET"
    assert TRANSFER_OUTCOME not in str(raised.value)
    assert "transfer" not in str(raised.value)
    assert not hasattr(raised.value, "__notes__")
    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_dropped_listing_raises_unchanged_and_nothing_is_posted(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, body=httpx2.RemoteProtocolError("synthetic"))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ConnectionFailedError) as raised:
        send(client, name)

    assert raised.value.method == "GET"
    assert not hasattr(raised.value, "__notes__")
    assert requests_sent(http) == [LISTING_GET]
