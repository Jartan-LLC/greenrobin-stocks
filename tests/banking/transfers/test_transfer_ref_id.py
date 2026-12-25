"""A deposit or withdrawal takes a caller's ``ref_id`` and carries the one sent on its error (#243).

Both transfer methods, on both clients, take a keyword-only ``ref_id``, last. One that isn't a
UUID in lower case with hyphens is refused before any request, the account listing included; a
valid one is sent unchanged in the one POST, the 401 resend included; ``None`` sends a fresh
UUID4. Every error after which the transfer may have been made carries the id sent as
``ref_id`` and in its note or at the end of its message; no other error carries either. The
unlink takes no ``ref_id`` and its errors carry none.
"""

import inspect
import typing
import uuid
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import install_session_hook
from tests.banking.transfers.listing import (
    LISTING_GET,
    register_listing,
    requests_sent,
    the_post,
)
from tests.banking.transfers.support import (
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    form,
    made,
    made_note,
    notes,
    transfer_reply,
    unlink_url,
)
from tests.conftest import UUID, HttpMock
from tests.request.support import RecordingHook, renew
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]

# A synthetic caller id, in the form ``str(uuid.uuid4())`` writes.
CALLER_ID = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"

TYPE_REFUSED = [
    pytest.param(1, "int", id="int"),
    pytest.param(CALLER_ID.encode(), "bytes", id="bytes"),
    pytest.param(uuid.UUID(CALLER_ID), "UUID", id="uuid-object"),
    pytest.param(True, "bool", id="bool"),
]
VALUE_REFUSED = [
    pytest.param("", id="empty"),
    pytest.param(CALLER_ID.upper(), id="upper-case"),
    pytest.param(CALLER_ID.replace("-", ""), id="no-hyphens"),
    pytest.param(f"{{{CALLER_ID}}}", id="braces"),
    pytest.param(f"urn:uuid:{CALLER_ID}", id="urn-prefix"),
    pytest.param(f" {CALLER_ID} ", id="whitespace"),
]
VALUE_MESSAGE = "ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it"

# Each failure of the POST after which the transfer may have been made.
NOTED = [
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param(
        {"status": 503, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
        id="503",
    ),
    pytest.param({"status": 408, "json": {"detail": "synthetic"}}, RequestRefusedError, id="408"),
    pytest.param({"status": 409, "json": {"detail": "synthetic"}}, RequestRefusedError, id="409"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="read-timeout"),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError, id="dropped"
    ),
]
# Each failure of the POST Robinhood didn't act on.
UNNOTED = [
    pytest.param({"status": 400, "json": {"detail": "synthetic"}}, RequestRefusedError, id="400"),
    pytest.param(
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
        id="429",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="refused"),
]
# Each success reply that can't be used, with the reason its message gives.
UNUSABLE = [
    pytest.param({"status": 204}, 204, "it has no body", id="no-body"),
    pytest.param({"status": 201, "json": {}}, 201, "it has no id", id="no-id"),
    pytest.param(
        {"status": 200, "json": transfer_reply(account_id="920000009")},
        200,
        "it names an account other than the one asked for",
        id="another-account",
    ),
]


def transfer(client: Client, name: str, **kwargs: Any) -> object:
    """Call the transfer method ``name`` for $100 through the one relationship."""
    method: Any = getattr(client, name)
    return method(RELATIONSHIP_URL, "100", **kwargs)


def posts(http: HttpMock) -> list[dict[str, str]]:
    """The form of every POST the mock received, in order."""
    return [form(call) for call in http.calls if call.request.method == "POST"]


@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_ref_id_is_the_last_keyword_only_parameter_defaulting_to_none(cls: type, name: str):
    method = getattr(cls, name)

    keyword_only = [
        p for p in inspect.signature(method).parameters.values() if p.kind is p.KEYWORD_ONLY
    ]

    assert keyword_only[-1].name == "ref_id"
    assert keyword_only[-1].default is None
    assert typing.get_type_hints(method)["ref_id"] == (str | None)


@pytest.mark.parametrize(("value", "type_name"), TYPE_REFUSED)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_ref_id_of_another_type_raises_type_error_before_any_request(
    client: Client, http: HttpMock, name: str, value: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        transfer(client, name, ref_id=value)

    assert str(raised.value) == f"ref_id must be a str or None, not {type_name}"
    assert http.calls == []


@pytest.mark.parametrize("value", VALUE_REFUSED)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_ref_id_not_written_as_uuid4_writes_one_raises_value_error_before_any_request(
    client: Client, http: HttpMock, name: str, value: str
):
    with pytest.raises(ValueError, match="ref_id") as raised:
        transfer(client, name, ref_id=value)

    assert str(raised.value) == VALUE_MESSAGE
    assert http.calls == []


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_caller_ref_id_is_sent_unchanged_in_one_post_whose_form_is_otherwise_the_same(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, status=201, json=transfer_reply())
    transfer(client, name)
    without = form(the_post(http))
    http.calls.clear()

    transfer(client, name, ref_id=CALLER_ID)

    sent = form(the_post(http))
    assert sent["ref_id"] == CALLER_ID
    assert {k: v for k, v in sent.items() if k != "ref_id"} == {
        k: v for k, v in without.items() if k != "ref_id"
    }


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_no_ref_id_sends_a_fresh_lower_case_uuid4_each_call(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, status=201, json=transfer_reply())

    transfer(client, name, ref_id=None)
    transfer(client, name, ref_id=None)

    first, second = (sent["ref_id"] for sent in posts(http))
    assert UUID.match(first)
    assert UUID.match(second)
    assert first != second


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_401_resend_carries_the_callers_ref_id_and_its_failure_carries_it_too(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    http.post(TRANSFERS_URL, status=401, json={"detail": "synthetic"})
    http.post(TRANSFERS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, name, ref_id=CALLER_ID)

    first, second = posts(http)
    assert first == second
    assert first["ref_id"] == CALLER_ID
    assert raised.value.status == 500
    assert raised.value.ref_id == CALLER_ID
    assert notes(raised.value) == [made_note(CALLER_ID)]


@pytest.mark.parametrize(("reply", "kind"), NOTED)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_failure_after_which_the_transfer_may_have_been_made_carries_the_ref_id(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[RequestFailedError]
):
    register_listing(http)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(kind) as raised:
        transfer(client, name, ref_id=CALLER_ID)

    assert type(raised.value) is kind
    assert raised.value.ref_id == CALLER_ID
    assert notes(raised.value) == [made_note(CALLER_ID)]
    assert form(the_post(http))["ref_id"] == CALLER_ID


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_drawn_ref_id_is_the_one_the_failure_carries(client: Client, http: HttpMock, name: str):
    register_listing(http)
    http.post(TRANSFERS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, name)

    drawn = form(the_post(http))["ref_id"]
    assert raised.value.ref_id == drawn
    assert notes(raised.value) == [made_note(drawn)]


@pytest.mark.parametrize(("reply", "kind"), UNNOTED)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refusal_or_a_failure_before_sending_carries_no_ref_id_and_no_note(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[RequestFailedError]
):
    register_listing(http)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(kind) as raised:
        transfer(client, name, ref_id=CALLER_ID)

    assert type(raised.value) is kind
    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert CALLER_ID not in str(raised.value)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_failed_listing_read_carries_no_ref_id_and_no_note(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, status=500, json={"detail": "synthetic"})
    http.post(TRANSFERS_URL, status=201, json=transfer_reply())

    with pytest.raises(RequestFailedError) as raised:
        transfer(client, name, ref_id=CALLER_ID)

    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize(("reply", "status", "reason"), UNUSABLE)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_unusable_success_reply_gives_the_ref_id_before_its_report_clause(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], status: int, reason: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, ref_id=CALLER_ID)

    assert str(raised.value) == (
        f"unexpected answer: POST {TRANSFERS_URL}, status {status}: the reply can't be read "
        f"as a BankTransfer ({reason}); {made(CALLER_ID)}; {ANSWER_CLAUSE}"
    )
    assert raised.value.ref_id == CALLER_ID
    assert notes(raised.value) == []
    the_post(http)


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_unlink_takes_no_ref_id(cls: type[Client] | type[AsyncClient]):
    assert "ref_id" not in inspect.signature(cls.unlink_bank_account).parameters


def test_an_unlink_failure_carries_its_own_note_and_no_ref_id(client: Client, http: HttpMock):
    http.post(unlink_url(RELATIONSHIP_ID), status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.unlink_bank_account(RELATIONSHIP_ID)

    assert raised.value.ref_id is None
    assert notes(raised.value) == [
        "The account may have been unlinked: read the linked bank accounts before trying again."
    ]
