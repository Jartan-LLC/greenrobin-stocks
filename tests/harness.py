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
client, whose state and private setters a case reads or sets directly. ``run_routine`` runs a
routine on a case's client through the core's drivers, as the client's own methods do. A test
module or conftest overrides ``harness_clients`` to run its cases on other compositions.

A WebSocket a case opens with the connection effect reaches the run's ``ScriptedStream``
(``harness_run.stream``), not the suite mock: the case scripts the opening's answer and
what the server sends, and reads what the routine offered and sent.

``build_client`` is the plain function behind the fixtures, usable without pytest, in a
child process too. ``tests/conftest.py`` registers the fixtures, so a case in any file under
``tests/`` needs no conftest edit.
"""

import asyncio
import collections
import contextlib
import functools
import inspect
import struct
import threading
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar, cast, overload

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine, run_async, run_sync
from greenrobin_stocks._request import install_session_hook

if TYPE_CHECKING:
    from tests.conftest import HttpMock

SYNTHETIC_AUTHORIZATION = "Bearer synthetic-harness-token"
CLIENT_KINDS = ("Client", "AsyncClient")

Handler = Callable[[httpx2.Request], httpx2.Response]

_T = TypeVar("_T")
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


# RFC 6455 framing, written out because the harness imports no WebSocket library.
_FIN = 0x80
_OPCODE = 0x0F
_TEXT = 0x1
_BINARY = 0x2
_CLOSE = 0x8
_LENGTH = 0x7F
_LENGTH_16 = 126
_LENGTH_64 = 127
_MASK_SIZE = 4

# Seconds a ``Client``'s scripted stream waits for the client's next read before it fails the
# test: with no bound, a client that stopped reading would hang the run, naming no test.
_READ_LIMIT = 10.0


def _frame(opcode: int, payload: bytes) -> bytes:
    """Return one final, unmasked frame, as a server sends it."""
    size = len(payload)
    if size < _LENGTH_16:
        head = struct.pack("!BB", _FIN | opcode, size)
    elif size < 1 << 16:
        head = struct.pack("!BBH", _FIN | opcode, _LENGTH_16, size)
    else:
        head = struct.pack("!BBQ", _FIN | opcode, _LENGTH_64, size)
    return head + payload


def _client_frames(data: bytes) -> Iterator[tuple[int, bytes]]:
    """Yield each masked frame a client wrote, as its opcode and unmasked payload."""
    at = 0
    while at < len(data):
        first, second = data[at], data[at + 1]
        if not first & _FIN:
            msg = "the scripted stream reads no fragmented message"
            raise AssertionError(msg)
        size, at = second & _LENGTH, at + 2
        if size == _LENGTH_16:
            (size,), at = struct.unpack_from("!H", data, at), at + 2
        elif size == _LENGTH_64:
            (size,), at = struct.unpack_from("!Q", data, at), at + 8
        mask, at = data[at : at + _MASK_SIZE], at + _MASK_SIZE
        payload = bytes(byte ^ mask[i % _MASK_SIZE] for i, byte in enumerate(data[at : at + size]))
        at += size
        yield first & _OPCODE, payload


class _SyncWire:
    """A ``Client``'s network stream: each read blocks until the script gives one.

    A ``Client`` reads in a thread of its own and counts the wire quiet while a read waits,
    so data given to a waiting read could still be unread when the routine's next wait
    starts its bound, which a fake clock ends at once. So ``push`` returns only once that
    read has taken the data and, unless the data ends the reading, the next read has begun,
    or once the client has closed the stream: a push from another thread, as a fake clock on
    the client's timer thread makes, can meet the client closing just after it took the data.
    """

    def __init__(self, wrote: Callable[[], None]) -> None:
        self.written = bytearray()
        self._wrote = wrote
        self._changed = threading.Condition()
        self._unread: collections.deque[bytes] = collections.deque()
        self._begun = 0
        self._taken = 0
        self._closed = False

    def push(self, data: bytes, *, last: bool = False) -> None:
        with self._changed:
            waiting = self._begun > self._taken
            self._unread.append(data)
            self._changed.notify_all()
            if not waiting:
                return
            taken = self._taken + 1
            if not self._changed.wait_for(
                lambda: (
                    self._closed or (self._taken >= taken and (last or self._begun > self._taken))
                ),
                _READ_LIMIT,
            ):
                msg = "the client stopped reading"
                raise AssertionError(msg)

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        with self._changed:
            self._begun += 1
            self._changed.notify_all()
            self._changed.wait_for(lambda: self._unread)
            self._taken += 1
            self._changed.notify_all()
            return self._unread.popleft()

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.written += buffer
        self._wrote()

    def close(self) -> None:
        with self._changed:
            self._closed = True
            self._unread.append(b"")
            self._changed.notify_all()

    def get_extra_info(self, info: str) -> object:
        return None


class _AsyncWire:
    """An ``AsyncClient``'s network stream: each read awaits the script's next one."""

    def __init__(self, wrote: Callable[[], None]) -> None:
        self.written = bytearray()
        self._wrote = wrote
        self._reads: asyncio.Queue[bytes] = asyncio.Queue()

    def push(self, data: bytes, *, last: bool = False) -> None:
        self._reads.put_nowait(data)

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        return await self._reads.get()

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        self.written += buffer
        self._wrote()

    async def aclose(self) -> None:
        self._reads.put_nowait(b"")


class ScriptedStream:
    """The server's end of a WebSocket a client opens with the connection effect.

    ``build_client(..., stream=...)`` sends it each request carrying ``Upgrade: websocket``.
    It answers 101, accepting the first subprotocol offered, with a network stream of the
    client's kind; or, after ``refuse``, the chosen status. Once open, the stream sends what
    the test scripted, in order, before the opening or after it: text messages (``text``),
    a binary message (``binary``), a close frame (``close``) or a transport failure
    (``fail``). What is scripted after ``after_sent`` waits for the client's message it
    names, as a server's answer does. Whatever was scripted
    before a wait ends that wait before its bound; with nothing scripted the stream is
    silent, so the bound ends the wait on the client's clock. No wait is on the wall clock
    and nothing reaches the network. A stream opens once.
    """

    def __init__(self) -> None:
        """Start unopened, answering an opening with 101."""
        self.openings: list[httpx2.Request] = []
        """Each opening request, in order."""
        self._lock = threading.Lock()
        self._refusal: httpx2.Response | None = None
        self._pending: list[bytes] = []
        self._wire: _SyncWire | _AsyncWire | None = None
        self._awaited: Callable[[str], bool] | None = None
        self._held: list[tuple[bytes, bool]] = []

    def refuse(self, status: int, *, json: Any = None) -> None:
        """Answer every later opening with ``status`` and the JSON body ``json``."""
        self._refusal = httpx2.Response(status, json=json)

    def text(self, *messages: str, last: bool = False) -> None:
        """Send each message as one text frame, in order.

        ``last`` says the client reads nothing after the final message, as after one over
        httpx2's message bound, which closes its session.
        """
        for index, message in enumerate(messages, start=1):
            self._push(_frame(_TEXT, message.encode()), last=last and index == len(messages))

    def binary(self, data: bytes) -> None:
        """Send ``data`` as one binary frame."""
        self._push(_frame(_BINARY, data))

    def close(self, code: int, reason: str = "") -> None:
        """Send a close frame with ``code`` and ``reason``."""
        self._push(_frame(_CLOSE, struct.pack("!H", code) + reason.encode()), last=True)

    def fail(self) -> None:
        """End the stream as a dropped connection does, a transport failure."""
        self._push(b"", last=True)

    def after_sent(self, awaited: Callable[[str], bool]) -> None:
        """Hold what is scripted from now on until the client sends a text message ``awaited`` accepts.

        A server answers a message only once it has it. Sent ahead, an answer can reach the
        client before it asked, and a close taken before the client's last send fails that
        send. Once the client has sent the message, the held frames follow in order and
        later ones go at once; a message it already sent releases them at once.

        ``awaited`` runs inside the client's own send, so it must not raise: an error there
        would come out of the library's send and read as a library failure.
        """
        with self._lock:
            if self._awaited is not None:
                msg = "a scripted stream holds for one message at a time"
                raise AssertionError(msg)
            if not any(map(awaited, self.sent)):
                self._awaited = awaited

    @property
    def subprotocols(self) -> list[tuple[str, ...]]:
        """The subprotocols each opening offered, in order."""
        return [
            tuple(name.strip() for name in offer.split(",")) if offer else ()
            for offer in (
                opening.headers.get("Sec-WebSocket-Protocol") for opening in self.openings
            )
        ]

    @property
    def sent(self) -> list[str]:
        """Each text message the client sent, in order."""
        return [payload.decode() for opcode, payload in self._frames() if opcode == _TEXT]

    @property
    def client_close(self) -> tuple[int, str] | None:
        """The code and reason of the close frame the client sent, if it sent one."""
        for opcode, payload in self._frames():
            if opcode == _CLOSE:
                (code,) = struct.unpack_from("!H", payload)
                return code, payload[2:].decode()
        return None

    def _frames(self) -> list[tuple[int, bytes]]:
        return [] if self._wire is None else list(_client_frames(bytes(self._wire.written)))

    def _push(self, data: bytes, *, last: bool = False) -> None:
        with self._lock:
            if self._awaited is not None:
                self._held.append((data, last))
                return
            wire = self._wire
            if wire is None:
                self._pending.append(data)
                return
        wire.push(data, last=last)

    def _wrote(self) -> None:
        """Release the held frames if the client has now sent the awaited message."""
        with self._lock:
            awaited, wire = self._awaited, self._wire
            if awaited is None or wire is None or not any(map(awaited, self.sent)):
                return
            self._awaited = None
            held, self._held = self._held, []
            # Under the lock, so a frame scripted meanwhile can't overtake the held ones.
            for data, last in held:
                wire.push(data, last=last)

    def _answer(self, request: httpx2.Request, *, asynchronous: bool) -> httpx2.Response:
        self.openings.append(request)
        if self._refusal is not None:
            return self._refusal
        offered = self.subprotocols[-1]
        headers = {"Sec-WebSocket-Protocol": offered[0]} if offered else {}
        with self._lock:
            if self._wire is not None:
                msg = "a scripted stream opens once"
                raise AssertionError(msg)
            self._wire = _AsyncWire(self._wrote) if asynchronous else _SyncWire(self._wrote)
            for data in self._pending:
                self._wire.push(data)
            self._pending.clear()
        return httpx2.Response(101, headers=headers, extensions={"network_stream": self._wire})


@overload
def build_client(
    cls: type[_SyncT],
    *,
    handler: Handler,
    logged_in: bool = True,
    clock: FakeClock | None = None,
    stream: ScriptedStream | None = None,
) -> _SyncT: ...


@overload
def build_client(
    cls: type[_AsyncT],
    *,
    handler: Handler,
    logged_in: bool = True,
    clock: FakeClock | None = None,
    stream: ScriptedStream | None = None,
) -> _AsyncT: ...


def build_client(
    cls: type[Client] | type[AsyncClient],
    *,
    handler: Handler,
    logged_in: bool = True,
    clock: FakeClock | None = None,
    stream: ScriptedStream | None = None,
) -> Client | AsyncClient:
    """Build a client of ``cls`` whose every request ``handler`` answers.

    The client gets an httpx2 client on ``MockTransport(handler)`` that follows redirects
    and sets no timeout, as a client's own would. Its caller closes that httpx2 client
    (``client._state.http``); the client leaves a passed-in one open.

    Args:
        cls: ``Client``, ``AsyncClient`` or a subclass of either.
        handler: Answers each request, as an ``httpx2.MockTransport`` handler.
        logged_in: Mark the client logged in, with a synthetic ``Authorization`` header and
            a session hook that does nothing, so a 401 is sent once more as a real session's
            is; a client not logged in keeps ``NO_SESSION_HOOK``, so its 401 is final.
        clock: The client's clock; a new ``FakeClock`` by default.
        stream: Answers each WebSocket opening in ``handler``'s place.

    Returns:
        The new client.
    """
    asynchronous = issubclass(cls, AsyncClient)
    if stream is not None:
        handler = functools.partial(_route, stream, handler, asynchronous=asynchronous)
    transport = httpx2.MockTransport(handler)
    if asynchronous:
        client: Client | AsyncClient = cls(
            http_client=httpx2.AsyncClient(transport=transport, follow_redirects=True, timeout=None)
        )
    else:
        client = cls(
            http_client=httpx2.Client(transport=transport, follow_redirects=True, timeout=None)
        )
    state = client._state
    if logged_in:
        state.set_logged_in(True)
        state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        install_session_hook(state, _LoggedInHook())
    state.set_clock(clock or FakeClock())
    return client


class _LoggedInHook:
    """A logged-in client's hook: it does nothing, but it runs, so a 401 is sent once more."""

    def before_request(
        self,
        state: ClientState,
    ) -> Routine[None]:
        yield from ()

    def after_unauthorized(
        self,
        state: ClientState,
        request: httpx2.Request,
    ) -> Routine[None]:
        yield from ()


def _route(
    stream: ScriptedStream, handler: Handler, request: httpx2.Request, *, asynchronous: bool
) -> httpx2.Response:
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return stream._answer(request, asynchronous=asynchronous)
    return handler(request)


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


def run_routine(client: Client, routine: Routine[_T]) -> _T:
    """Run ``routine`` on ``client`` through the core's driver, as the client's own methods do.

    On a ``Client`` it is ``run_sync``; on the handle a case's ``AsyncClient`` run gives, it is
    ``run_async``, run to completion on that run's event loop.

    Args:
        client: A case's ``client`` or ``logged_out_client``, or a ``Client`` built otherwise.
        routine: The routine, built on ``client._state``.

    Returns:
        The routine's result.
    """
    if isinstance(client, _AsyncHandle):
        return client._harness_runner.run(run_async(client._harness_client._state, routine))
    return run_sync(client._state, routine)


@dataclass(frozen=True)
class HarnessRun:
    """One run of a case: which client it runs on, its fake clock, the client and its stream."""

    kind: str
    clock: FakeClock
    client: Client | AsyncClient
    stream: ScriptedStream


_RUNS = pytest.StashKey[dict[str, HarnessRun]]()


@pytest.fixture
def harness_clients() -> tuple[type[Client], type[AsyncClient]]:
    """The classes a case runs on; override it to run cases on other compositions."""
    return Client, AsyncClient


@contextlib.contextmanager
def _on_item(request: pytest.FixtureRequest, run: HarnessRun) -> Generator[None, None, None]:
    """Keep ``run`` on the case's item, where ``harness_run`` finds it, until the block ends."""
    runs = request.node.stash.setdefault(_RUNS, {})
    runs[request.fixturename] = run
    try:
        yield
    finally:
        # pytest keeps every item, and so its stash, until the session ends.
        del runs[request.fixturename]


def _serve(
    request: pytest.FixtureRequest,
    classes: tuple[type[Client], type[AsyncClient]],
    http: "HttpMock",
    *,
    logged_in: bool,
) -> Iterator[Client]:
    kind = cast("str", request.param)
    clock = FakeClock()
    stream = ScriptedStream()
    sync_cls, async_cls = classes
    if kind == "Client":
        client = build_client(
            sync_cls, handler=http.handle, logged_in=logged_in, clock=clock, stream=stream
        )
        with _on_item(request, HarnessRun(kind, clock, client, stream)):
            try:
                yield client
            finally:
                cast("httpx2.Client", client._state.http).close()
        return
    async_client = build_client(
        async_cls, handler=http.handle, logged_in=logged_in, clock=clock, stream=stream
    )
    with (
        _on_item(request, HarnessRun(kind, clock, async_client, stream)),
        asyncio.Runner() as runner,
    ):
        try:
            yield cast("Client", _AsyncHandle(async_client, runner))
        finally:
            runner.run(cast("httpx2.AsyncClient", async_client._state.http).aclose())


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
