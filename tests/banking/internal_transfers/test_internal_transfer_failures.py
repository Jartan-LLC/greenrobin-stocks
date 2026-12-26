"""Failures of a transfer between accounts: what each raises, its note, and whether create was sent.

A failed read raises the request path's exception with no POST sent. A validation answer that isn't
``isSuccess`` true, and a pre-create answer that asks for an action or can't be used, raise
``UnexpectedResponseError`` before create is sent, with that request's URL. A failure of either POST
once sent, except a 4xx refusal other than a 408 or 409, carries the note that the transfer may have
been made; a create reply without a usable transfer id says so in its message. An ``AsyncClient``
call cancelled once a POST was sent raises ``CancelledError`` with no note. Every failure answer
here is synthetic: none has been recorded.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.banking.internal_transfers.support import (
    ACTION_DETAIL,
    ALL_FIVE,
    CREATE_URL,
    LISTING_FULL_URL,
    LISTING_GET,
    MADE_NOTE,
    MAY_HAVE,
    OFFERED_GET,
    PRE_CREATE_DETAIL,
    PRE_CREATE_URL,
    READS,
    TRANSFER_ACCOUNTS_URL,
    VALIDATION_DETAIL,
    VALIDATION_URL,
    cancel_when_sent,
    create_reply,
    notes,
    register,
    requests_sent,
    transfer,
)
from tests.banking.transfers.support import SENT_FAILURES, UNNOTED_FAILURES
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

UP_TO_PRE_CREATE = [*READS, ("POST", PRE_CREATE_URL)]
WORKFLOW_REFUSAL = {"verification_workflow": {"id": "synthetic", "workflow_status": "synthetic"}}


# A failed read: no POST is sent


@pytest.mark.parametrize(
    ("url", "sent"),
    [
        (LISTING_FULL_URL, [LISTING_GET]),
        (TRANSFER_ACCOUNTS_URL, [LISTING_GET, OFFERED_GET]),
        (VALIDATION_URL, READS),
    ],
    ids=["listing", "transfer-accounts", "validation"],
)
def test_a_refused_read_raises_with_no_post_and_no_note(
    client: Client, http: HttpMock, url: str, sent: list[tuple[str, str]]
):
    http.get(url, status=403, json={"detail": "synthetic"})
    register(http)

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, "1")

    assert raised.value.status == 403
    assert notes(raised.value) == []
    assert requests_sent(http) == sent


# Validation: only ``isSuccess`` true lets the transfer go on


@pytest.mark.parametrize(
    "answer",
    [{"isSuccess": False}, {}, {"isSuccess": "true"}, {"isSuccess": None}, [True], "ok"],
    ids=["false", "absent", "string", "null", "list", "string-answer"],
)
def test_a_validation_answer_that_isnt_success_raises_before_any_post(
    client: Client, http: HttpMock, answer: object
):
    register(http, validation=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        VALIDATION_URL,
        None,
        answer,
    )
    assert str(error) == (
        f"unexpected answer: GET {VALIDATION_URL}: {VALIDATION_DETAIL}; {ANSWER_CLAUSE}"
    )
    assert notes(error) == []
    assert requests_sent(http) == READS


def test_a_validation_body_that_isnt_json_raises_the_request_paths_error_before_any_post(
    client: Client, http: HttpMock
):
    http.get(VALIDATION_URL, body="not json")
    register(http)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    assert (raised.value.url, raised.value.status) == (VALIDATION_URL, 200)
    assert notes(raised.value) == []
    assert requests_sent(http) == READS


# Pre-create: an empty action list lets create go out; anything else raises with create unsent


def test_a_pre_create_asking_for_an_action_raises_and_create_isnt_sent(
    client: Client, http: HttpMock
):
    answer = {"pre_transfer_actions": [{"type": "synthetic"}]}
    register(http, pre_create=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        PRE_CREATE_URL,
        200,
        answer,
    )
    assert str(error) == (
        f"unexpected answer: POST {PRE_CREATE_URL}, status 200: {ACTION_DETAIL}; {ANSWER_CLAUSE}"
    )
    assert notes(error) == []
    assert requests_sent(http) == UP_TO_PRE_CREATE


@pytest.mark.parametrize(
    "answer",
    [{}, {"pre_transfer_actions": None}, {"pre_transfer_actions": "none"}, [], "ok"],
    ids=["empty-object", "null-actions", "string-actions", "list", "string"],
)
def test_a_pre_create_answer_of_another_shape_raises_and_create_isnt_sent(
    client: Client, http: HttpMock, answer: object
):
    register(http, pre_create=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.url, error.status, error.body) == (PRE_CREATE_URL, 200, answer)
    assert str(error).endswith(f"{PRE_CREATE_DETAIL}; {ANSWER_CLAUSE}")
    assert notes(error) == []
    assert requests_sent(http) == UP_TO_PRE_CREATE


def test_a_pre_create_answered_with_no_body_raises_and_create_isnt_sent(
    client: Client, http: HttpMock
):
    http.post(PRE_CREATE_URL, status=200, body="")
    register(http)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    assert (raised.value.url, raised.value.status, raised.value.body) == (PRE_CREATE_URL, 200, None)
    assert str(raised.value).endswith(f"{PRE_CREATE_DETAIL}; {ANSWER_CLAUSE}")
    assert notes(raised.value) == []
    assert requests_sent(http) == UP_TO_PRE_CREATE


# A failure of either POST once sent carries the note; a 4xx refusal other than a 408 or 409 and
# a failure before connecting carry none


@pytest.mark.parametrize(
    ("reply", "kind"), [(r, k) for _, r, k in SENT_FAILURES], ids=[i for i, _, _ in SENT_FAILURES]
)
def test_a_pre_create_failing_once_sent_carries_the_note_and_create_isnt_sent(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[RequestFailedError]
):
    http.post(PRE_CREATE_URL, **reply)
    register(http)

    with pytest.raises(kind) as raised:
        transfer(client, "1")

    assert type(raised.value) is kind
    assert (raised.value.method, raised.value.url) == ("POST", PRE_CREATE_URL)
    assert notes(raised.value) == [MADE_NOTE]
    assert requests_sent(http) == UP_TO_PRE_CREATE


@pytest.mark.parametrize(
    ("reply", "kind"), [(r, k) for _, r, k in SENT_FAILURES], ids=[i for i, _, _ in SENT_FAILURES]
)
def test_a_create_failing_once_sent_carries_the_note(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[RequestFailedError]
):
    http.post(CREATE_URL, **reply)
    register(http)

    with pytest.raises(kind) as raised:
        transfer(client, "1")

    assert type(raised.value) is kind
    assert (raised.value.method, raised.value.url) == ("POST", CREATE_URL)
    assert notes(raised.value) == [MADE_NOTE]
    assert requests_sent(http) == ALL_FIVE


@pytest.mark.parametrize("url", [PRE_CREATE_URL, CREATE_URL], ids=["pre-create", "create"])
@pytest.mark.parametrize(
    ("reply", "kind"),
    [(r, k) for _, r, k in UNNOTED_FAILURES],
    ids=[i for i, _, _ in UNNOTED_FAILURES],
)
def test_a_4xx_refusal_or_a_failure_before_connecting_carries_no_note(
    client: Client, http: HttpMock, url: str, reply: dict[str, Any], kind: type[RequestFailedError]
):
    http.post(url, **reply)
    register(http)

    with pytest.raises(kind) as raised:
        transfer(client, "1")

    assert type(raised.value) is kind
    assert notes(raised.value) == []
    assert requests_sent(http) == (UP_TO_PRE_CREATE if url == PRE_CREATE_URL else ALL_FIVE)


@pytest.mark.parametrize("url", [PRE_CREATE_URL, CREATE_URL], ids=["pre-create", "create"])
def test_a_refusal_naming_a_verification_workflow_raises_refused_with_no_note(
    client: Client, http: HttpMock, url: str
):
    http.post(url, status=403, json=WORKFLOW_REFUSAL)
    register(http)

    with pytest.raises(RequestRefusedError) as raised:
        transfer(client, "1")

    assert (raised.value.url, raised.value.status, raised.value.body) == (
        url,
        403,
        WORKFLOW_REFUSAL,
    )
    assert notes(raised.value) == []
    assert requests_sent(http) == (UP_TO_PRE_CREATE if url == PRE_CREATE_URL else ALL_FIVE)


# A create reply without a usable transfer id: the transfer may have been made


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"transfer_id": None},
        {"transfer_id": ""},
        {k: v for k, v in create_reply().items() if k != "transfer_id"},
        WORKFLOW_REFUSAL,
    ],
    ids=["empty-object", "null-id", "empty-id", "reply-without-id", "verification-workflow"],
)
def test_a_create_reply_with_no_transfer_id_says_the_transfer_may_have_been_made(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    register(http, create=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", CREATE_URL, 200, reply)
    assert str(error) == (
        f"unexpected answer: POST {CREATE_URL}, status 200: the reply can't be read as an "
        f"InternalTransfer (it has no id); {ANSWER_CLAUSE}; {MAY_HAVE}"
    )
    assert error.__cause__ is None
    assert requests_sent(http) == ALL_FIVE


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"transfer_id": 5}, "InternalTransfer.transfer_id: expected a string"),
        ({"transfer_id": {"id": "x"}}, "InternalTransfer.transfer_id: expected a string"),
        ([create_reply()], "InternalTransfer: expected a JSON object"),
        ("synthetic", "InternalTransfer: expected a JSON object"),
    ],
    ids=["numeric-id", "object-id", "list", "string"],
)
def test_a_create_reply_that_cant_be_read_is_a_request_failure_never_unreadable_field(
    client: Client, http: HttpMock, reply: object, reason: str
):
    register(http, create=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.url, error.status, error.body) == (CREATE_URL, 200, reply)
    assert str(error).endswith(
        f"the reply can't be read as an InternalTransfer ({reason}); {ANSWER_CLAUSE}; {MAY_HAVE}"
    )
    assert isinstance(error.__cause__, UnreadableFieldError)


def test_a_create_answered_with_no_body_says_the_transfer_may_have_been_made(
    client: Client, http: HttpMock
):
    http.post(CREATE_URL, status=200, body="")
    register(http)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    assert (raised.value.url, raised.value.body) == (CREATE_URL, None)
    assert str(raised.value).endswith(f"{ANSWER_CLAUSE}; {MAY_HAVE}")
    assert notes(raised.value) == []


# Cancellation: no note, whichever POST was waiting


@pytest.mark.parametrize(
    ("pending", "sent"),
    [(PRE_CREATE_URL, UP_TO_PRE_CREATE), (CREATE_URL, ALL_FIVE)],
    ids=["pre-create", "create"],
)
def test_an_async_transfer_cancelled_once_a_post_was_sent_raises_with_no_note(
    pending: str, sent: list[tuple[str, str]]
):
    error, received = cancel_when_sent(pending)

    assert notes(error) == []
    assert [
        (r.method, str(r.url) if str(r.url) == LISTING_FULL_URL else str(r.url).split("?", 1)[0])
        for r in received
    ] == sent


def test_nothing_raised_by_the_transport_is_swallowed(client: Client, http: HttpMock):
    http.get(TRANSFER_ACCOUNTS_URL, body=httpx2.ConnectError("synthetic"))
    register(http)

    with pytest.raises(ConnectionFailedError):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize(
    ("kind", "reply"),
    [
        (RequestTimeoutError, {"body": httpx2.ReadTimeout("synthetic")}),
        (RetryLaterError, {"status": 503, "json": {}, "headers": {"Retry-After": "1"}}),
    ],
    ids=["timeout", "503"],
)
def test_a_create_failure_is_raised_after_exactly_one_create(
    client: Client, http: HttpMock, kind: type[RequestFailedError], reply: dict[str, Any]
):
    http.post(CREATE_URL, **reply)
    register(http)

    with pytest.raises(kind):
        transfer(client, "1")

    assert [m for m, url in requests_sent(http) if url == CREATE_URL] == ["POST"]
