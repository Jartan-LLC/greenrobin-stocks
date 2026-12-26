"""The ref_id sent with an order's or a transfer's POST travels with its may-have-acted outcome.

``RequestFailedError.ref_id`` is ``None`` on every error as built. ``noting_outcome`` given a
``ref_id`` notes the outcome with the id and sets ``ref_id`` on exactly the errors it notes; without
one it notes the plain outcome and sets nothing, as the cancel callers use it. The send step
``post_with_ref_id`` reads a success reply with the area's reader, given the id-bearing outcome,
and sets ``ref_id`` on any request failure that reader raises.
"""

import copy
import inspect
import json
import pickle
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._request import entries, install_session_hook, request
from greenrobin_stocks._request.values import JSONValue
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.request.support import API, JSON_PAYLOAD, REFUSAL, URL, RecordingHook, renew
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

REF_ID = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
OUTCOME = "the synthetic action may have been taken: read it back before trying again"
PLAIN_NOTE = "The synthetic action may have been taken: read it back before trying again."
ID_OUTCOME = f"{OUTCOME}; its ref_id is {REF_ID}"
ID_NOTE = (
    "The synthetic action may have been taken: read it back before trying again; "
    f"its ref_id is {REF_ID}."
)
OTHER_URL = f"{API}/synthetic-other/"
RECORD = "a synthetic record"

# Each failure: an id and the mock's reply to the POST.
NOTED = [
    ("500", {"status": 500, "json": REFUSAL}),
    ("503", {"status": 503, "json": REFUSAL, "headers": {"Retry-After": "1"}}),
    ("408", {"status": 408, "json": REFUSAL}),
    ("409", {"status": 409, "json": REFUSAL}),
    ("read-timeout", {"body": httpx2.ReadTimeout("synthetic")}),
    ("dropped-after-sending", {"body": httpx2.RemoteProtocolError("synthetic")}),
]
UNNOTED = [
    ("400", {"status": 400, "json": REFUSAL}),
    ("401", {"status": 401, "json": {"detail": "expired"}}),
    ("429", {"status": 429, "json": REFUSAL, "headers": {"Retry-After": "1"}}),
    ("refused-before-sending", {"body": httpx2.ConnectError("synthetic")}),
]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


def noted_failure(client: Client, *, noted_url: str = URL, **ref_id: str) -> RequestFailedError:
    """The error ``noting_outcome`` raises around a POST to ``URL``, told it is about ``noted_url``."""
    routine = request(client._state, "POST", URL, json=JSON_PAYLOAD)
    with pytest.raises(RequestFailedError) as raised:
        run_routine(client, entries.noting_outcome(routine, noted_url, OUTCOME, **ref_id))
    return raised.value


# The attribute: declared on the base class, None on every kind as built, kept by copies

BUILT = [
    RequestFailedError(method="POST", url=URL),
    RequestRefusedError(method="POST", url=URL, status=500, body=REFUSAL),
    UnexpectedResponseError(method="POST", url=URL, status=201),
    RequestTimeoutError(method="POST", url=URL),
    ConnectionFailedError(method="POST", url=URL),
    RetryLaterError(method="POST", url=URL, status=503, retry_after=1.0),
    CancelAllError(
        cancelled_ids=["a"],
        failed_ids=["b"],
        first_failure=RequestRefusedError(method="POST", url=URL, status=400, body=REFUSAL),
    ),
]


def test_ref_id_is_declared_on_the_request_failure_class_as_an_optional_str():
    assert inspect.get_annotations(RequestFailedError)["ref_id"] == str | None
    assert RequestFailedError.ref_id is None


@pytest.mark.parametrize("error", BUILT, ids=lambda error: type(error).__name__)
def test_every_kind_as_built_has_no_ref_id(error: RequestFailedError):
    assert error.ref_id is None
    assert "ref_id" not in inspect.signature(type(error)).parameters


COPIES: dict[str, Callable[[RequestFailedError], RequestFailedError]] = {
    "pickle": lambda error: pickle.loads(pickle.dumps(error)),  # noqa: S301 -- our own bytes
    "copy": copy.copy,
    "deepcopy": copy.deepcopy,
}


@pytest.mark.parametrize("copier", COPIES.values(), ids=list(COPIES))
@pytest.mark.parametrize("error", BUILT, ids=lambda error: type(error).__name__)
def test_a_set_ref_id_survives_pickle_and_copy(
    error: RequestFailedError, copier: Callable[[RequestFailedError], RequestFailedError]
):
    error = copy.copy(error)
    error.ref_id = REF_ID

    copied = copier(error)

    assert type(copied) is type(error)
    assert copied.ref_id == REF_ID
    assert vars(copied) == vars(error)


# noting_outcome with a ref_id: the id-bearing note and the attribute, together or not at all


@pytest.mark.parametrize("reply", [r for _, r in NOTED], ids=[i for i, _ in NOTED])
def test_a_failure_robinhood_may_have_acted_on_carries_the_id_note_and_ref_id(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(URL, **reply)

    error = noted_failure(client, ref_id=REF_ID)

    assert notes(error) == [ID_NOTE]
    assert error.ref_id == REF_ID
    assert REF_ID not in str(error)


@pytest.mark.parametrize("reply", [r for _, r in UNNOTED], ids=[i for i, _ in UNNOTED])
def test_a_refusal_or_an_unsent_post_carries_neither_note_nor_ref_id(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(URL, **reply)

    error = noted_failure(client, ref_id=REF_ID)

    assert notes(error) == []
    assert error.ref_id is None
    assert "ref_id" not in vars(error)


def test_a_failure_naming_another_url_carries_neither_note_nor_ref_id(
    client: Client, http: HttpMock
):
    http.post(URL, status=500, json=REFUSAL)

    error = noted_failure(client, noted_url=OTHER_URL, ref_id=REF_ID)

    assert notes(error) == []
    assert error.ref_id is None


def test_a_5xx_to_the_resend_after_a_401_carries_the_id_note_and_ref_id(
    client: Client, http: HttpMock
):
    http.post(URL, status=401, json={"detail": "expired"})
    http.post(URL, status=502, json=REFUSAL)
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(
            client,
            entries.post_noting_outcome(
                client._state, URL, json=JSON_PAYLOAD, outcome=OUTCOME, ref_id=REF_ID
            ),
        )

    assert (raised.value.status, notes(raised.value), raised.value.ref_id) == (
        502,
        [ID_NOTE],
        REF_ID,
    )
    assert [json.loads(c.request.content) for c in http.calls] == [JSON_PAYLOAD, JSON_PAYLOAD]


# Without a ref_id, noting_outcome behaves as the cancel callers use it: the plain note, no id


@pytest.mark.parametrize("reply", [r for _, r in NOTED], ids=[i for i, _ in NOTED])
def test_without_a_ref_id_the_note_is_the_plain_outcome_and_no_ref_id_is_set(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(URL, **reply)

    error = noted_failure(client)

    assert notes(error) == [PLAIN_NOTE]
    assert error.ref_id is None
    assert "ref_id" not in vars(error)


# The send step: one POST, the reader given the id-bearing outcome, ref_id on its failures


def synthetic_record(value: JSONValue | None) -> dict[str, JSONValue]:
    if not isinstance(value, dict):
        raise UnreadableFieldError(model="SyntheticRecord", path=None, expected="an object")
    return value


def synthetic_id(record: dict[str, JSONValue]) -> str | None:
    value = record.get("id")
    return value if isinstance(value, str) else None


def reading(answer: entries.Answer, outcome: str) -> dict[str, JSONValue]:
    """Read the reply as a synthetic record with an id, as an area's ``order_of_reply`` does."""
    return entries.reply_record(
        answer,
        synthetic_record,
        synthetic_id,
        url=URL,
        record=RECORD,
        outcome=outcome,
    )


def send(client: Client, reader: Callable[[entries.Answer, str], Any] = reading) -> Any:
    return run_routine(
        client,
        entries.post_with_ref_id(
            client._state, URL, json=JSON_PAYLOAD, ref_id=REF_ID, outcome=OUTCOME, reader=reader
        ),
    )


def test_a_readable_reply_returns_the_readers_record_given_the_id_outcome(
    client: Client, http: HttpMock
):
    http.post(URL, status=201, json={"id": "synthetic-order"})
    given: list[str] = []

    def reader(answer: entries.Answer, outcome: str) -> dict[str, JSONValue]:
        given.append(outcome)
        return reading(answer, outcome)

    record = send(client, reader)

    assert record == {"id": "synthetic-order"}
    assert given == [ID_OUTCOME]
    assert [json.loads(c.request.content) for c in http.calls] == [JSON_PAYLOAD]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"status": 201}, "it has no body"),
        ({"status": 201, "json": {"state": "queued"}}, "it has no id"),
    ],
    ids=["no-body", "no-id"],
)
def test_an_unreadable_reply_carries_ref_id_then_the_id_outcome_then_the_report_clause(
    client: Client, http: HttpMock, reply: dict[str, Any], reason: str
):
    http.post(URL, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        send(client)

    assert raised.value.ref_id == REF_ID
    assert str(raised.value).endswith(
        f"the reply can't be read as {RECORD} ({reason}); {ANSWER_CLAUSE}; {ID_OUTCOME}"
    )
    assert notes(raised.value) == []


def test_a_readers_own_unexpected_response_error_carries_ref_id(client: Client, http: HttpMock):
    http.post(URL, status=201, json={"id": "synthetic-order", "account_id": "another"})

    def reader(answer: entries.Answer, outcome: str) -> object:
        raise entries.unreadable_reply(
            answer, url=URL, record=RECORD, reason="it names another account", outcome=outcome
        )

    with pytest.raises(UnexpectedResponseError) as raised:
        send(client, reader)

    assert raised.value.ref_id == REF_ID
    assert str(raised.value).endswith(f"(it names another account); {ANSWER_CLAUSE}; {ID_OUTCOME}")


def test_a_failed_post_through_the_send_step_carries_the_id_note_and_ref_id(
    client: Client, http: HttpMock
):
    http.post(URL, status=500, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        send(client)

    assert (notes(raised.value), raised.value.ref_id) == ([ID_NOTE], REF_ID)
    assert len(http.calls) == 1


def test_a_refusal_through_the_send_step_carries_neither(client: Client, http: HttpMock):
    http.post(URL, status=400, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        send(client)

    assert (notes(raised.value), raised.value.ref_id) == ([], None)
