"""Synthetic values for the request path's tests, and clients built outside the harness.

Every URL, account number, token and body here is made up. The redirect cases run each
case on the harness's client and on two clients the case builds itself: one with its own
httpx2 client (``Client()``, which follows redirects) and one on a caller-built
``httpx2.Client()`` with httpx2's defaults (which doesn't). Both reach the suite mock
through httpx2's patched default transports. ``CountingAuth`` is a caller's own httpx2
``auth=`` for the cases on a caller-built client that carries one.

The bound, header and session-hook cases add: a builder taking ``timeout=`` and a
caller-built ``http_client``; ``GatedClock``, whose waits block until the test releases
them, so a case can act while a request waits; ``RecordingHook``, a session hook as the
session side will install one; one request of each kind, registered on the mock; and
``fail_in_a_request_hook``, for a failure raised outside httpx2's transport call.
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Generator, Mapping
from pathlib import Path
from typing import Any, TypeVar

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import OMITTED, ClientState, Routine, run_async, run_sync
from greenrobin_stocks._request import JSONValue, paginate, read_document, request
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, run_routine

_T = TypeVar("_T")

API = "https://api.robinhood.com"
NUMMUS = "https://nummus.robinhood.com"
OTHER_HOST = "https://other.example.com"
URL = f"{API}/synthetic/"
ACCOUNT_NUMBER = "5QR00000"
QUERY_VALUE = "synthetic-query-value"
# A URL holding an account number in its path and a query value, and its redacted form.
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT_NUMBER}/positions/?cursor={QUERY_VALUE}"
REDACTED_ACCOUNT_URL = f"{API}/accounts/{{id}}/positions/"
REFUSAL = {"detail": "Not enough buying power."}
# How a refusal's message quotes REFUSAL's reason, after the status.
SAID = ", saying 'Not enough buying power.'"
HTML = "<html><body>synthetic error page</body></html>"
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\nsynthetic statement\n%%EOF\n"
# Every value a message must never hold, beside the body it was answered with.
SECRETS = (ACCOUNT_NUMBER, QUERY_VALUE, SYNTHETIC_AUTHORIZATION, "synthetic-harness-token")

# The leak check's planted set: letters, digits and "-" only, so a value's URL, JSON and
# form encodings equal it; each holds a digit, and none is part of another or of fixed text.
PLANTED_ACCESS_TOKEN = "acc-Tk7Qw2"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN = "ref-Rk4Mz8"  # noqa: S105 -- synthetic
PLANTED_AUTHORIZATION = "auth-Hv3Ln5"
PLANTED_PASSWORD = "pwd-Xc9Jd1"  # noqa: S105 -- synthetic
PLANTED_MFA_SECRET = "mfa-Bn6Wq3"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN = "dev-Pz2Ks7"  # noqa: S105 -- synthetic
PLANTED_ACCOUNT_NUMBER = "9QZ71234"
PLANTED = (
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    PLANTED_AUTHORIZATION,
    PLANTED_PASSWORD,
    PLANTED_MFA_SECRET,
    PLANTED_DEVICE_TOKEN,
    PLANTED_ACCOUNT_NUMBER,
)
# A URL holding the planted account number in a path segment, and its redacted form.
PLANTED_ACCOUNT_PATH = f"{API}/accounts/{PLANTED_ACCOUNT_NUMBER}/"
REDACTED_PLANTED_ACCOUNT_PATH = f"{API}/accounts/{{id}}/"

HARNESS = "harness"
OWN = "own"
CALLER_BUILT = "caller-built"

Make = Callable[[ClientState], Routine[_T]]


def run(build: str, client: Client, kind: str, make: Make[_T]) -> _T:
    """Run the routine ``make`` gives for a client's state, on the client ``build`` names.

    Args:
        build: ``HARNESS`` (the harness's ``client``), ``OWN`` or ``CALLER_BUILT``.
        client: The harness's client for the case.
        kind: The run's kind, ``"Client"`` or ``"AsyncClient"``.
        make: Returns the routine to run, given the state of the client it runs on.

    Returns:
        The routine's result.
    """
    if build == HARNESS:
        return run_routine(client, make(client._state))
    return run_built(kind, make, own=build == OWN)


def run_built(  # noqa: PLR0913 -- each a way the case's client is built
    kind: str,
    make: Make[_T],
    *,
    own: bool,
    params: Mapping[str, str] | None = None,
    timeout: float = OMITTED,
    http_client: httpx2.Client | httpx2.AsyncClient | None = None,
) -> _T:
    """Run a routine on a new client of ``kind``, closed afterwards.

    The client carries the synthetic ``Authorization`` header and is not marked logged in:
    the request path doesn't read the flag.

    Args:
        kind: ``"Client"`` or ``"AsyncClient"``.
        make: Returns the routine to run, given the new client's state.
        own: Give the client its own httpx2 client; otherwise ``http_client``, or one built
            here with httpx2's defaults, which doesn't follow redirects.
        params: Default query parameters of the httpx2 client built here.
        timeout: The client's ``timeout``; left out by default.
        http_client: A caller-built httpx2 client of the kind's type, left open afterwards.

    Returns:
        The routine's result.
    """
    if kind == "Client":
        assert http_client is None or isinstance(http_client, httpx2.Client)
        return _run_sync(
            make, own=own, params=params, client_timeout=timeout, http_client=http_client
        )
    assert http_client is None or isinstance(http_client, httpx2.AsyncClient)
    return asyncio.run(
        _run_async(make, own=own, params=params, client_timeout=timeout, http_client=http_client)
    )


def _run_sync(
    make: Make[_T],
    *,
    own: bool,
    params: Mapping[str, str] | None,
    client_timeout: float,
    http_client: httpx2.Client | None,
) -> _T:
    if own:
        with Client(timeout=client_timeout) as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return run_sync(client._state, make(client._state))
    if http_client is not None:
        with Client(http_client=http_client, timeout=client_timeout) as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return run_sync(client._state, make(client._state))
    with (
        httpx2.Client(params=params) as http,
        Client(http_client=http, timeout=client_timeout) as client,
    ):
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        return run_sync(client._state, make(client._state))


async def _run_async(
    make: Make[_T],
    *,
    own: bool,
    params: Mapping[str, str] | None,
    client_timeout: float,
    http_client: httpx2.AsyncClient | None,
) -> _T:
    if own:
        async with AsyncClient(timeout=client_timeout) as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return await run_async(client._state, make(client._state))
    if http_client is not None:
        async with AsyncClient(http_client=http_client, timeout=client_timeout) as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return await run_async(client._state, make(client._state))
    async with (
        httpx2.AsyncClient(params=params) as http,
        AsyncClient(http_client=http, timeout=client_timeout) as client,
    ):
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        return await run_async(client._state, make(client._state))


def caller_http(kind: str, **settings: Any) -> httpx2.Client | httpx2.AsyncClient:
    """Return a caller-built httpx2 client of the kind's type, on the suite mock.

    Args:
        kind: ``"Client"`` or ``"AsyncClient"``.
        **settings: The httpx2 client's settings, such as ``timeout`` or ``headers``.
    """
    if kind == "Client":
        return httpx2.Client(**settings)
    return httpx2.AsyncClient(**settings)


# The Authorization a caller's own httpx2 auth writes; synthetic.
CALLER_AUTHORIZATION = "Basic c3ludGhldGljLWNhbGxlcg=="


class CountingAuth(httpx2.Auth):
    """A caller's own httpx2 ``auth``: sets ``CALLER_AUTHORIZATION`` and counts its runs.

    httpx2's default ``sync_auth_flow`` and ``async_auth_flow`` wrap ``auth_flow``, so one
    serves both client kinds.
    """

    def __init__(self) -> None:
        self.runs = 0

    def auth_flow(
        self, request: httpx2.Request
    ) -> Generator[httpx2.Request, httpx2.Response, None]:
        """Count the run and set the caller's ``Authorization`` on ``request``."""
        self.runs += 1
        request.headers["Authorization"] = CALLER_AUTHORIZATION
        yield request


def close_http(http: httpx2.Client | httpx2.AsyncClient) -> None:
    """Close a caller-built httpx2 client of either kind."""
    if isinstance(http, httpx2.Client):
        http.close()
    else:
        asyncio.run(http.aclose())


def fail_in_a_request_hook(
    http: httpx2.Client | httpx2.AsyncClient, failure: Exception, url: str
) -> None:
    """Make ``http``'s request event hook raise ``failure`` for each request to ``url``.

    httpx2 runs the hook outside its transport call, so it sets no request on ``failure``.
    """

    def refuse(request: httpx2.Request) -> None:
        if str(request.url) == url:
            raise failure

    async def refuse_async(request: httpx2.Request) -> None:
        refuse(request)

    if isinstance(http, httpx2.AsyncClient):
        http.event_hooks["request"].append(refuse_async)
    else:
        http.event_hooks["request"].append(refuse)


# One request of each kind the path sends: GET, POST, DELETE, a document and two pages.
DOCUMENT = f"{API}/documents/synthetic/download/"
PAGES = f"{API}/synthetic-pages/"
LATER_PAGE = f"{API}/synthetic-pages/?cursor=c2"
JSON_PAYLOAD: dict[str, JSONValue] = {"symbol": "AAPL", "quantity": "1"}
KIND_COUNT = 6


def register_every_kind(http: HttpMock) -> None:
    """Register a 200 for each request ``every_kind`` sends."""
    http.get(URL, json={"ok": True})
    http.post(URL, json={"ok": True})
    http.delete(URL, json={"ok": True})
    http.get(DOCUMENT, body=PDF)
    http.get(PAGES, query={}, json={"results": [1], "next": LATER_PAGE})
    http.get(LATER_PAGE, json={"results": [2], "next": None})


def every_kind(state: ClientState) -> Routine[list[object]]:
    """Make one call of each kind and return their results; they send ``KIND_COUNT`` requests.

    The kinds are a GET, a POST, a DELETE, a document and a paginated read.
    """
    return [
        (yield from request(state, "GET", URL)),
        (yield from request(state, "POST", URL, json=JSON_PAYLOAD)),
        (yield from request(state, "DELETE", URL)),
        (yield from read_document(state, DOCUMENT)),
        (yield from paginate(state, PAGES)),
    ]


EVERY_KIND_RESULT = [{"ok": True}, {"ok": True}, {"ok": True}, PDF, [1, 2]]


def get(url: str = URL, *, hooked: bool = True) -> Make[object]:
    """Return a ``make`` that sends a GET of ``url``."""

    def make(state: ClientState) -> Routine[object]:
        return request(state, "GET", url, hooked=hooked)

    return make


GATE_LIMIT = 5.0


class GatedClock:
    """A clock whose waits are recorded, then held until the test calls ``release``.

    ``entered`` (threads) and ``aentered`` (tasks) are set when a wait starts, so the test
    knows a request is waiting. A wait never released fails after ``GATE_LIMIT`` seconds
    rather than hanging the suite.
    """

    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self._now = now
        self.waits: list[float] = []
        self.entered = threading.Event()
        self.aentered = asyncio.Event()
        self._released = threading.Event()
        self._areleased = asyncio.Event()

    def now(self) -> float:
        return self._now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.entered.set()
        if not self._released.wait(GATE_LIMIT):
            raise AssertionError("a blocking wait was never released")

    async def asleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.aentered.set()
        await asyncio.wait_for(self._areleased.wait(), GATE_LIMIT)

    def release(self) -> None:
        """Let every wait, current and later, return."""
        self._released.set()
        self._areleased.set()


RENEWED_AUTHORIZATION = "Bearer synthetic-renewed"
HookCall = Callable[[ClientState], Routine[None]]


class RecordingHook:
    """A session hook that records its calls, then runs what the case gives it.

    ``records`` holds ``("before", <requests the mock had received>)`` per pre-request
    call and ``("401", <the Authorization the 401 request carried>)`` per 401 call;
    ``states`` the state each call got.
    """

    def __init__(
        self,
        http: HttpMock,
        *,
        before: HookCall | None = None,
        unauthorized: HookCall | None = None,
    ) -> None:
        self._http = http
        self._before = before
        self._unauthorized = unauthorized
        self.records: list[tuple[str, object]] = []
        self.states: list[ClientState] = []

    def before_request(self, state: ClientState) -> Routine[None]:
        self.records.append(("before", len(self._http.calls)))
        self.states.append(state)
        if self._before is not None:
            yield from self._before(state)

    def after_unauthorized(self, state: ClientState, request: httpx2.Request) -> Routine[None]:
        self.records.append(("401", request.headers.get("Authorization")))
        self.states.append(state)
        if self._unauthorized is not None:
            yield from self._unauthorized(state)


def renew(state: ClientState) -> Routine[None]:
    """A hook call that puts a new synthetic ``Authorization`` on the client."""
    state.set_header("Authorization", RENEWED_AUTHORIZATION)
    yield from ()


def raising(exc: Exception) -> HookCall:
    """Return a hook call that raises ``exc``."""

    def call(state: ClientState) -> Routine[None]:
        raise exc
        yield

    return call


def assert_no_secret(exc: BaseException, *also: str) -> None:
    """Assert the exception's message and ``args`` hold no planted value, nor any of ``also``."""
    text = " ".join([str(exc), *map(str, exc.args)])
    for value in (*SECRETS, *also):
        assert value not in text, f"{value!r} in {text!r}"


def assert_unchained(exc: BaseException) -> None:
    """Assert the exception chains no other exception, as cause or as context."""
    assert exc.__cause__ is None
    assert exc.__context__ is None


def logging_state() -> tuple[object, ...]:
    """The root's level and handlers, ``logging.disable``, and every logger's level and handlers."""
    loggers = {
        name: logger
        for name, logger in logging.root.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    return (
        logging.root.level,
        list(logging.root.handlers),
        logging.root.manager.disable,
        {name: (logger.level, list(logger.handlers)) for name, logger in loggers.items()},
    )


ROOT = Path(__file__).parents[2]
DOCS = ROOT / "docs"
PAGE = DOCS / "logging.md"


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def section(text: str, title: str) -> str:
    """The body of the ``##`` section ``title``, up to the next ``##`` heading."""
    start = text.index(f"\n## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


# Too deep for json.loads, which raises RecursionError rather than a ValueError on it.
TOO_DEEP = "[" * 100_000


FAILURES = [
    pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, id="refused"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="connect"),
    pytest.param({"body": "<html>synthetic</html>"}, UnexpectedResponseError, id="not-json"),
]
