"""A POST's failure that Robinhood may have acted on carries the outcome as a note.

``post_noting_outcome`` notes every failure of its POST once it was sent except a refusal with a
4xx status other than 408 or 409: a 5xx, a 408 or 409, a timeout or a dropped connection after
sending, a success status with a body that isn't JSON. Any other 4xx refusal, a failure before
the connection was made and a failure of a request the session hook sends get no note. Either way
the error is the one ``request`` raises for the same answer: the same kind, message and attributes.
"""

import json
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
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import install_session_hook, request
from greenrobin_stocks._request.entries import Answer, post_noting_outcome
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.request.support import (
    API,
    JSON_PAYLOAD,
    REFUSAL,
    URL,
    RecordingHook,
    raising,
    renew,
)

pytestmark = pytest.mark.unit

OUTCOME = "the synthetic action may have been taken: read it back before trying again"
NOTE = "The synthetic action may have been taken: read it back before trying again."
HOOK_URL = f"{API}/synthetic-renewal/"

# Each failure: an id, the mock's reply and the exception kind it raises.
NOTED = [
    ("408", {"status": 408, "json": REFUSAL}, RequestRefusedError),
    ("409", {"status": 409, "json": REFUSAL}, RequestRefusedError),
    ("500", {"status": 500, "json": REFUSAL}, RequestRefusedError),
    ("502", {"status": 502, "body": "synthetic gateway page"}, RequestRefusedError),
    ("503", {"status": 503, "json": REFUSAL, "headers": {"Retry-After": "1"}}, RetryLaterError),
    ("read-timeout", {"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
    ("write-timeout", {"body": httpx2.WriteTimeout("synthetic")}, RequestTimeoutError),
    ("dropped", {"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError),
    ("read-error", {"body": httpx2.ReadError("synthetic")}, ConnectionFailedError),
    ("not-json-201", {"status": 201, "body": "not json"}, UnexpectedResponseError),
]
UNNOTED = [
    ("400", {"status": 400, "json": REFUSAL}, RequestRefusedError),
    ("404", {"status": 404, "json": REFUSAL}, RequestRefusedError),
    ("429", {"status": 429, "json": REFUSAL, "headers": {"Retry-After": "1"}}, RetryLaterError),
    ("connect", {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ("connect-timeout", {"body": httpx2.ConnectTimeout("synthetic")}, RequestTimeoutError),
    ("pool-timeout", {"body": httpx2.PoolTimeout("synthetic")}, RequestTimeoutError),
]


def post(client: Client, **body: Any) -> Answer:
    return run_routine(client, post_noting_outcome(client._state, URL, outcome=OUTCOME, **body))


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


def failures(http: HttpMock, client: Client, reply: dict[str, Any]) -> list[RequestFailedError]:
    """The error ``request`` raises for ``reply`` to a POST, then the one the helper raises."""
    raised: list[RequestFailedError] = []
    for send in (
        lambda: run_routine(client, request(client._state, "POST", URL, json=JSON_PAYLOAD)),
        lambda: post(client, json=JSON_PAYLOAD),
    ):
        http.post(URL, **reply)
        with pytest.raises(RequestFailedError) as caught:
            send()
        raised.append(caught.value)
    return raised


def assert_unchanged(plain: RequestFailedError, noted: RequestFailedError) -> None:
    """Assert the helper's error is the one ``request`` raised, but for a note."""
    assert type(noted) is type(plain)
    assert (str(noted), noted.args) == (str(plain), plain.args)
    assert (noted.method, noted.url, noted.status, noted.body) == (
        plain.method,
        plain.url,
        plain.status,
        plain.body,
    )
    assert noted.__cause__ is None
    assert notes(plain) == []


# A failure once the POST was sent, except a 4xx refusal other than 408 or 409, carries the note


@pytest.mark.parametrize(
    ("reply", "kind"), [(r, k) for _, r, k in NOTED], ids=[i for i, _, _ in NOTED]
)
def test_a_failure_once_the_post_was_sent_carries_the_outcome_note(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[RequestFailedError]
):
    plain, noted = failures(http, client, reply)

    assert type(noted) is kind
    assert notes(noted) == [NOTE]
    assert_unchanged(plain, noted)


# Any other 4xx refusal and a POST that was never sent carry none


@pytest.mark.parametrize(
    ("reply", "kind"), [(r, k) for _, r, k in UNNOTED], ids=[i for i, _, _ in UNNOTED]
)
def test_a_4xx_refusal_or_an_unsent_post_carries_no_note(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[RequestFailedError]
):
    plain, noted = failures(http, client, reply)

    assert type(noted) is kind
    assert notes(noted) == []
    assert_unchanged(plain, noted)


# A failure of a request the session hook sends carries none: the POST wasn't sent, or
# was answered 401


@pytest.mark.parametrize(
    "renewal",
    [
        RetryLaterError(method="POST", url=HOOK_URL, status=503, body=REFUSAL),
        # A renewal held off after such an answer: the library's one refusal with no status.
        RetryLaterError(method="POST", url=HOOK_URL, detail="not sent", retry_after=30),
    ],
    ids=["503", "held-off"],
)
def test_a_session_hook_failure_before_the_post_carries_no_note(
    client: Client, http: HttpMock, renewal: RetryLaterError
):
    install_session_hook(client._state, RecordingHook(http, before=raising(renewal)))

    with pytest.raises(RetryLaterError) as raised:
        post(client, json=JSON_PAYLOAD)

    assert raised.value is renewal
    assert notes(raised.value) == []
    assert http.calls == []


def test_a_renewal_failing_after_a_401_carries_no_note(client: Client, http: HttpMock):
    http.post(URL, status=401, json={"detail": "expired"})
    http.post(HOOK_URL, status=502, json=REFUSAL)

    def failing_renewal(state: ClientState) -> Routine[None]:
        yield from request(state, "POST", HOOK_URL, hooked=False)

    install_session_hook(client._state, RecordingHook(http, unauthorized=failing_renewal))

    with pytest.raises(RequestRefusedError) as raised:
        post(client, json=JSON_PAYLOAD)

    assert (raised.value.url, raised.value.status) == (HOOK_URL, 502)
    assert notes(raised.value) == []
    assert [str(c.request.url) for c in http.calls] == [URL, HOOK_URL]


# A resend after a 401 that fails once sent carries the note: Robinhood may have acted on it


def test_a_5xx_to_the_resend_after_a_401_carries_the_outcome_note(client: Client, http: HttpMock):
    http.post(URL, status=401, json={"detail": "expired"})
    http.post(URL, status=502, json=REFUSAL)
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))

    with pytest.raises(RequestRefusedError) as raised:
        post(client, json=JSON_PAYLOAD)

    assert (raised.value.url, raised.value.status) == (URL, 502)
    assert notes(raised.value) == [NOTE]
    assert [str(c.request.url) for c in http.calls] == [URL, URL]


# A POST that succeeds returns its answer, its body sent as given


def test_a_post_that_succeeds_returns_its_answer(client: Client, http: HttpMock):
    http.post(URL, status=201, json={"id": "synthetic"})

    answer = post(client, json=JSON_PAYLOAD)

    assert answer == Answer(201, {"id": "synthetic"})
    assert [json.loads(c.request.content) for c in http.calls] == [JSON_PAYLOAD]


def test_a_post_sends_a_form_as_a_form(client: Client, http: HttpMock):
    http.post(URL, status=204)

    answer = post(client, data={"amount": "1"})

    assert answer == Answer(204, None)
    assert [c.request.content for c in http.calls] == [b"amount=1"]


def test_a_post_sends_its_query_and_notes_a_failure_with_one(client: Client, http: HttpMock):
    http.post(URL, query={"synthetic": "1"}, status=502, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        post(client, params={"synthetic": "1"}, json=JSON_PAYLOAD)

    assert notes(raised.value) == [NOTE]
    assert raised.value.url == URL
    assert [str(c.request.url) for c in http.calls] == [f"{URL}?synthetic=1"]
