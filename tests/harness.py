"""The test harness: write a case once, run it on a ``Client`` and on an ``AsyncClient``.

A case is a test that takes the ``client`` fixture, annotated as the ``Client`` whose
methods it calls::

    def test_quote(client: Client, http: HttpMock) -> None:
        http.get(QUOTE_URL, json={...})
        assert client.get_quote("AAPL").symbol == "AAPL"

It runs twice, as ``test_quote[Client]`` and ``test_quote[AsyncClient]``. On the
``AsyncClient`` run, ``client`` is a handle typed as ``Client`` whose coroutine methods run
to completion on that run's own event loop, so the same case text awaits them. Each run
builds new clients on the suite mock (``http``, through a ``MockTransport``), logged in
with a synthetic ``Authorization`` header and given a ``FakeClock``; ``logged_out_client``
is the same, not logged in. ``harness_run`` gives the run's kind, clock and underlying
client, whose state and private setters a case reads or sets directly. A test module or
conftest overrides ``harness_clients`` to run its cases on other compositions.

``build_client`` is the plain function behind the fixtures, usable without pytest, in a
child process too. ``tests/conftest.py`` registers the fixtures, so a case in any file under
``tests/`` needs no conftest edit. This module imports no interim module, so it keeps working
when the interim path is removed.
"""

import asyncio
import functools
import inspect
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar, cast, overload

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import set_clock, set_logged_in

if TYPE_CHECKING:
    from tests.conftest import HttpMock

SYNTHETIC_AUTHORIZATION = "Bearer synthetic-harness-token"
CLIENT_KINDS = ("Client", "AsyncClient")

Handler = Callable[[httpx2.Request], httpx2.Response]

_SyncT = TypeVar("_SyncT", bound=Client)
_AsyncT = TypeVar("_AsyncT", bound=AsyncClient)


class FakeClock:
    """A clock whose waits return at once and move its time forward by the wait."""

    def __init__(self, now: float = 1_700_000_000.0) -> None:
        """Start at ``now``, in seconds since the epoch."""
        self._now = now
        self.waits: list[float] = []

    def now(self) -> float:
        """Return the clock's current time."""
        return self._now

    def sleep(self, seconds: float) -> None:
        """Advance the clock by ``seconds``, or not at all if it is negative."""
        self._advance(seconds)

    async def asleep(self, seconds: float) -> None:
        """Advance the clock as ``sleep`` does, without yielding to the event loop."""
        self._advance(seconds)

    def _advance(self, seconds: float) -> None:
        waited = max(seconds, 0.0)
        self.waits.append(waited)
        self._now += waited


@overload
def build_client(
    cls: type[_SyncT], *, handler: Handler, logged_in: bool = True, clock: FakeClock | None = None
) -> _SyncT: ...


@overload
def build_client(
    cls: type[_AsyncT], *, handler: Handler, logged_in: bool = True, clock: FakeClock | None = None
) -> _AsyncT: ...


def build_client(
    cls: type[Client] | type[AsyncClient],
    *,
    handler: Handler,
    logged_in: bool = True,
    clock: FakeClock | None = None,
) -> Client | AsyncClient:
    """Build a client of ``cls`` whose every request ``handler`` answers.

    The client gets an httpx2 client on ``MockTransport(handler)`` that follows redirects
    and sets no timeout, as a client's own would. Its caller closes that httpx2 client
    (``client._state.http``); the client leaves a passed-in one open.

    Args:
        cls: ``Client``, ``AsyncClient`` or a subclass of either.
        handler: Answers each request, as an ``httpx2.MockTransport`` handler.
        logged_in: Mark the client logged in, with a synthetic ``Authorization`` header.
        clock: The client's clock; a new ``FakeClock`` by default.

    Returns:
        The new client.
    """
    transport = httpx2.MockTransport(handler)
    if issubclass(cls, AsyncClient):
        client: Client | AsyncClient = cls(
            http_client=httpx2.AsyncClient(transport=transport, follow_redirects=True, timeout=None)
        )
    else:
        client = cls(
            http_client=httpx2.Client(transport=transport, follow_redirects=True, timeout=None)
        )
    state = client._state
    if logged_in:
        set_logged_in(state, True)
        state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
    set_clock(state, clock or FakeClock())
    return client


class _AsyncHandle:
    """Looks like a ``Client``: each coroutine method of its ``AsyncClient`` runs to completion."""

    def __init__(self, client: AsyncClient, runner: asyncio.Runner) -> None:
        self._harness_client = client
        self._harness_runner = runner

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._harness_client, name)
        if not inspect.iscoroutinefunction(attribute):
            return attribute
        runner = self._harness_runner

        @functools.wraps(attribute)
        def run(*args: Any, **kwargs: Any) -> Any:
            return runner.run(attribute(*args, **kwargs))

        return run


@dataclass(frozen=True)
class HarnessRun:
    """One run of a case: which client it runs on, its fake clock and the client itself."""

    kind: str
    clock: FakeClock
    client: Client | AsyncClient


_RUNS = pytest.StashKey[dict[str, HarnessRun]]()


@pytest.fixture
def harness_clients() -> tuple[type[Client], type[AsyncClient]]:
    """The classes a case runs on; override it to run cases on other compositions."""
    return Client, AsyncClient


def _serve(
    request: pytest.FixtureRequest,
    classes: tuple[type[Client], type[AsyncClient]],
    http: "HttpMock",
    *,
    logged_in: bool,
) -> Iterator[Client]:
    kind = cast("str", request.param)
    clock = FakeClock()
    sync_cls, async_cls = classes
    if kind == "Client":
        client = build_client(sync_cls, handler=http.handle, logged_in=logged_in, clock=clock)
        request.node.stash.setdefault(_RUNS, {})[request.fixturename] = HarnessRun(
            kind, clock, client
        )
        try:
            yield client
        finally:
            cast("httpx2.Client", client._state.http).close()
        return
    async_client = build_client(async_cls, handler=http.handle, logged_in=logged_in, clock=clock)
    request.node.stash.setdefault(_RUNS, {})[request.fixturename] = HarnessRun(
        kind, clock, async_client
    )
    runner = asyncio.Runner()
    try:
        yield cast("Client", _AsyncHandle(async_client, runner))
    finally:
        runner.run(cast("httpx2.AsyncClient", async_client._state.http).aclose())
        runner.close()


@pytest.fixture(params=CLIENT_KINDS)
def client(
    request: pytest.FixtureRequest,
    harness_clients: tuple[type[Client], type[AsyncClient]],
    http: "HttpMock",
) -> Iterator[Client]:
    """A logged-in client on the suite mock, once a ``Client`` and once an ``AsyncClient``."""
    yield from _serve(request, harness_clients, http, logged_in=True)


@pytest.fixture(params=CLIENT_KINDS)
def logged_out_client(
    request: pytest.FixtureRequest,
    harness_clients: tuple[type[Client], type[AsyncClient]],
    http: "HttpMock",
) -> Iterator[Client]:
    """The same as ``client``, not logged in."""
    yield from _serve(request, harness_clients, http, logged_in=False)


@pytest.fixture
def harness_run(request: pytest.FixtureRequest) -> HarnessRun:
    """The current run of the case's ``client`` or ``logged_out_client``."""
    used = [name for name in ("client", "logged_out_client") if name in request.fixturenames]
    if len(used) != 1:
        pytest.fail("harness_run needs a case that takes one of client and logged_out_client")
    request.getfixturevalue(used[0])
    return request.node.stash[_RUNS][used[0]]
