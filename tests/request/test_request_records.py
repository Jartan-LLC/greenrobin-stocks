"""The request path's own log records: one DEBUG per send, INFO before each resend.

Records are captured at DEBUG for every logger and only the ``greenrobin_stocks`` ones are
compared, as ``(logger, level, message)``. Each case asserts one exact list, the same on the
``[Client]`` and ``[AsyncClient]`` runs, so the two clients log alike (AC-001-6).
"""

import email.utils
import logging

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine, set_clock
from greenrobin_stocks._request import install_session_hook, request
from greenrobin_stocks._request.settings import MAX_RETRIES
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import (
    API,
    CALLER_BUILT,
    DOCUMENT,
    HARNESS,
    JSON_PAYLOAD,
    LATER_PAGE,
    PAGES,
    PLANTED_ACCOUNT_PATH,
    REDACTED_PLANTED_ACCOUNT_PATH,
    REFUSAL,
    URL,
    HookCall,
    RecordingHook,
    every_kind,
    get,
    raising,
    register_every_kind,
    run,
)

pytestmark = pytest.mark.unit

LOGGER = "greenrobin_stocks._request.attempt"
DATA = {"ok": True}
START = f"{API}/redirecting/"
TARGET = f"{API}/redirected/"

Record = tuple[str, str, str]


@pytest.fixture(autouse=True)
def _debug(caplog: pytest.LogCaptureFixture) -> None:  # pyright: ignore[reportUnusedFunction]
    caplog.set_level(logging.DEBUG)


def library(caplog: pytest.LogCaptureFixture) -> list[Record]:
    return [
        (r.name, r.levelname, r.getMessage())
        for r in caplog.records
        if r.name.startswith("greenrobin_stocks")
    ]


def sent(method: str, url: str, status: int) -> Record:
    return (LOGGER, "DEBUG", f"Sent {method} {url}: status {status}")


def failed(method: str, url: str, kind: str) -> Record:
    return (LOGGER, "DEBUG", f"Sent {method} {url}: {kind}")


def retrying(method: str, url: str, status: int, pause: str, send: int) -> Record:
    return (
        LOGGER,
        "INFO",
        f"Retrying {method} {url} after status {status}: waiting {pause} s before send {send}",
    )


def resending(method: str, url: str) -> Record:
    return (LOGGER, "INFO", f"Sending {method} {url} once more after the session hook")


def send(client: Client, method: Method, url: str = URL, *, hooked: bool = True) -> object:
    body = JSON_PAYLOAD if method in {"POST", "PATCH"} else None
    return client._run(request(client._state, method, url, json=body, hooked=hooked))


def hooked(client: Client, http: HttpMock, **calls: HookCall | None) -> RecordingHook:
    hook = RecordingHook(http, **calls)
    install_session_hook(client._state, hook)
    return hook


# AC-001-3: one DEBUG record per answered request and page, and nothing else


def test_each_answered_request_and_page_gets_one_debug_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    register_every_kind(http)

    client._run(every_kind(client._state))

    assert library(caplog) == [
        sent("GET", URL, 200),
        sent("POST", URL, 200),
        sent("DELETE", URL, 200),
        sent("GET", DOCUMENT, 200),
        sent("GET", PAGES, 200),
        sent("GET", PAGES, 200),  # the later page, its query dropped
    ]
    assert LATER_PAGE.startswith(PAGES)


def test_the_record_names_the_redacted_url_without_ids_or_query(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    http.get(PLANTED_ACCOUNT_PATH, json=DATA)

    client._run(
        request(client._state, "GET", f"{PLANTED_ACCOUNT_PATH}?q=1", params={"cursor": "c9"})
    )

    assert library(caplog) == [sent("GET", REDACTED_PLANTED_ACCOUNT_PATH, 200)]


# AC-001-3b: a transport failure gets one DEBUG record naming the kind, nothing above DEBUG


@pytest.mark.parametrize(
    ("answer", "kind", "raised"),
    [
        (httpx2.ReadTimeout("synthetic"), "timed out", RequestTimeoutError),
        (httpx2.ConnectError("synthetic"), "connection failed", ConnectionFailedError),
        (b"not gzip", "unexpected answer", UnexpectedResponseError),
    ],
    ids=["timeout", "transport-error", "undecodable"],
)
def test_a_transport_failure_gets_one_debug_record_naming_its_kind(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    caplog: pytest.LogCaptureFixture,
    client: Client,
    http: HttpMock,
    answer: object,
    kind: str,
    raised: type[Exception],
):
    http.get(URL, body=answer, headers={"Content-Encoding": "gzip"})

    with pytest.raises(raised):
        send(client, "GET")

    assert library(caplog) == [failed("GET", URL, kind)]


@pytest.mark.parametrize("build", [HARNESS, CALLER_BUILT])
def test_too_many_redirects_gets_one_connection_failed_record(
    caplog: pytest.LogCaptureFixture,
    build: str,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
):
    http.get(START, status=302, headers={"Location": START})

    with pytest.raises(ConnectionFailedError):
        run(build, client, harness_run.kind, get(START))

    assert library(caplog) == [failed("GET", START, "connection failed")]


def test_an_exception_the_path_lets_through_gets_no_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    error = RuntimeError("synthetic programming error")
    http.get(URL, body=error)

    with pytest.raises(RuntimeError) as raised:
        send(client, "GET")

    assert raised.value is error
    assert library(caplog) == []


# AC-001-3c: a refused or undecodable answer gets only its DEBUG record


@pytest.mark.parametrize(
    ("status", "body", "raised"),
    [
        (400, REFUSAL, RequestRefusedError),
        (404, REFUSAL, RequestRefusedError),
        (500, "synthetic server error", RequestRefusedError),
        (200, "not json", UnexpectedResponseError),
    ],
    ids=["400", "404", "500", "200-not-json"],
)
@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "DELETE"])
def test_a_refused_or_unusable_answer_gets_only_its_debug_record(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    caplog: pytest.LogCaptureFixture,
    client: Client,
    http: HttpMock,
    method: Method,
    status: int,
    body: object,
    raised: type[Exception],
):
    if isinstance(body, str):
        http.add(method, URL, status=status, body=body)
    else:
        http.add(method, URL, status=status, json=body)

    with pytest.raises(raised):
        send(client, method)

    assert library(caplog) == [sent(method, URL, status)]


# Hops are inside the send step: one record, the asked-for URL and the final status


@pytest.mark.parametrize("build", [HARNESS, CALLER_BUILT])
def test_a_followed_redirect_gets_one_record_for_the_asked_for_url(
    caplog: pytest.LogCaptureFixture,
    build: str,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
):
    http.get(START, status=302, headers={"Location": TARGET})
    http.get(TARGET, json=DATA)

    assert run(build, client, harness_run.kind, get(START)) == DATA
    assert len(http.calls) == 2
    assert library(caplog) == [sent("GET", START, 200)]


# AC-001-4: one INFO record before the retry's wait


class OrderClock:
    """A clock that notes, at each wait, how many library records were emitted before it."""

    def __init__(self, caplog: pytest.LogCaptureFixture, now: float) -> None:
        self._caplog = caplog
        self._now = now
        self.waits: list[tuple[float, int]] = []

    def now(self) -> float:
        return self._now

    def sleep(self, seconds: float) -> None:
        self.waits.append((seconds, len(library(self._caplog))))

    async def asleep(self, seconds: float) -> None:
        self.sleep(seconds)


def test_a_retried_get_gets_an_info_record_before_the_wait(
    caplog: pytest.LogCaptureFixture, client: Client, harness_run: HarnessRun, http: HttpMock
):
    clock = OrderClock(caplog, harness_run.clock.now())
    set_clock(harness_run.client._state, clock)
    http.get(URL, status=429, headers={"Retry-After": "2"}, json=REFUSAL)
    http.get(URL, json=DATA)

    assert send(client, "GET") == DATA
    assert library(caplog) == [
        sent("GET", URL, 429),
        retrying("GET", URL, 429, "2", 2),
        sent("GET", URL, 200),
    ]
    assert clock.waits == [(2.0, 2)]  # waited after the INFO record, before the second send


# AC-001-4c: a zero or past Retry-After names a wait of 0


@pytest.mark.parametrize("past", [False, True], ids=["zero", "past-date"])
def test_a_retry_without_a_wait_names_a_wait_of_zero(
    caplog: pytest.LogCaptureFixture,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    past: bool,
):
    header = email.utils.formatdate(harness_run.clock.now() - 60, usegmt=True) if past else "0"
    http.get(URL, status=429, headers={"Retry-After": header})
    http.get(URL, json=DATA)

    assert send(client, "GET") == DATA
    assert library(caplog) == [
        sent("GET", URL, 429),
        retrying("GET", URL, 429, "0", 2),
        sent("GET", URL, 200),
    ]


# AC-001-4b: one INFO record per resend sent, none for an answer not resent


def test_a_get_refused_until_retry_later_gets_one_info_per_resend(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    for _ in range(MAX_RETRIES + 1):
        http.get(URL, status=503, headers={"Retry-After": "1"})

    with pytest.raises(RetryLaterError):
        send(client, "GET")

    expected: list[Record] = []
    for n in range(1, MAX_RETRIES + 1):
        expected += [sent("GET", URL, 503), retrying("GET", URL, 503, "1", n + 1)]
    assert library(caplog) == [*expected, sent("GET", URL, 503)]


@pytest.mark.parametrize(
    ("method", "retry_after"), [("POST", "1"), ("PATCH", "1"), ("DELETE", "1"), ("GET", "600")]
)
def test_an_answer_not_resent_gets_no_info_record(
    caplog: pytest.LogCaptureFixture,
    client: Client,
    http: HttpMock,
    method: Method,
    retry_after: str,
):
    http.add(method, URL, status=429, headers={"Retry-After": retry_after})

    with pytest.raises(RetryLaterError):
        send(client, method)

    assert library(caplog) == [sent(method, URL, 429)]


# AC-001-5: one INFO record before the 401 resend


def test_the_401_resend_gets_one_info_record_between_its_sends(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    hooked(client, http)
    http.post(URL, status=401, json=REFUSAL)
    http.post(URL, status=201, json=DATA)

    assert send(client, "POST") == DATA
    assert library(caplog) == [
        sent("POST", URL, 401),
        resending("POST", URL),
        sent("POST", URL, 201),
    ]


def test_a_second_401_gets_no_second_info_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    hooked(client, http)
    http.post(URL, status=401, json=REFUSAL)

    with pytest.raises(RequestRefusedError):
        send(client, "POST")

    assert library(caplog) == [
        sent("POST", URL, 401),
        resending("POST", URL),
        sent("POST", URL, 401),
    ]


class SyntheticHookError(Exception):
    """Raised by a test hook."""


def test_a_hook_whose_401_call_raises_gets_no_info_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    hooked(client, http, unauthorized=raising(SyntheticHookError("synthetic")))
    http.post(URL, status=401, json=REFUSAL)

    with pytest.raises(SyntheticHookError):
        send(client, "POST")

    assert library(caplog) == [sent("POST", URL, 401)]


def test_with_the_default_hook_the_one_resend_gets_its_info_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    http.post(URL, status=401, json=REFUSAL)

    with pytest.raises(RequestRefusedError):
        send(client, "POST")

    assert len(http.calls) == 2
    assert library(caplog) == [
        sent("POST", URL, 401),
        resending("POST", URL),
        sent("POST", URL, 401),
    ]


def test_an_unhooked_401_is_not_resent_and_gets_no_info_record(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    http.post(URL, status=401, json=REFUSAL)

    with pytest.raises(RequestRefusedError):
        send(client, "POST", hooked=False)

    assert library(caplog) == [sent("POST", URL, 401)]


# The retry and the resend number the sends across both counters


def test_a_retry_then_a_401_resend_number_their_sends_in_turn(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    hooked(client, http)
    http.get(URL, status=503, headers={"Retry-After": "1"})
    http.get(URL, status=401, json=REFUSAL)
    http.get(URL, json=DATA)

    assert send(client, "GET") == DATA
    assert library(caplog) == [
        sent("GET", URL, 503),
        retrying("GET", URL, 503, "1", 2),
        sent("GET", URL, 401),
        resending("GET", URL),
        sent("GET", URL, 200),
    ]


# Hook calls get no record; a request the hook sends unhooked gets its own


REFRESH = f"{API}/synthetic-token/"


def refresh(state: ClientState) -> Routine[None]:
    yield from request(state, "GET", REFRESH, hooked=False)


def test_the_hook_calls_get_no_record_and_its_own_request_gets_one(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    hooked(client, http, before=refresh)
    http.get(REFRESH, json=DATA)
    http.get(URL, json=DATA)

    assert send(client, "GET") == DATA
    assert library(caplog) == [sent("GET", REFRESH, 200), sent("GET", URL, 200)]
