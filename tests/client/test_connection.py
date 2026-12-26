"""The connection effects: a long-lived WebSocket, on the sync driver and the async one.

Each opening goes through the client's own httpx2 client, the one ``http_client=`` passed
in: a ``MockTransport`` answers 101 with a fake network stream that speaks WebSocket frames
(wsproto, server side). No test waits on the wall clock for a bound: a bound runs on
``FakeClock``, whose waits end at once, or on ``HeldClock``, whose waits don't end, so that
a wait ends only by a message, a stop or a cancellation. One case opens a loopback socket,
since what it shows, a read blocked on a socket that another thread closes, no fake has.
"""

import asyncio
import linecache
import queue
import signal
import socket
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from types import FrameType
from typing import Literal, TypeVar

import httpcore2
import httpx2
import pytest
from httpx2.websockets import WebSocketDisconnect, WebSocketNetworkError
from wsproto.connection import Connection as Wire, ConnectionType
from wsproto.events import CloseConnection, Event, TextMessage

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import (
    AsyncConnection,
    ClientState,
    Clock,
    Connection,
    Quiet,
    Routine,
    SyncConnection,
    close_connection,
    connection as connection_module,
    open_connection,
    receive_message,
    run_async,
    run_sync,
    send_message,
)
from greenrobin_stocks._request.attempt import build_request
from greenrobin_stocks._request.errors import RequestRefusedError
from greenrobin_stocks._request.judge import json_result
from greenrobin_stocks._request.settings import RequestSettings, request_timeout
from greenrobin_stocks._request.useragent import USER_AGENT
from tests.harness import SYNTHETIC_AUTHORIZATION, FakeClock, build_client

pytestmark = pytest.mark.unit

Kind = Literal["sync", "async"]
KINDS: tuple[Kind, ...] = ("sync", "async")

STREAM_URL = "wss://stream.example.test/legend/v2/"
SUBPROTOCOLS = ("bearer", "sample-access-token")
BOUND = 30.0
# A failing case's own limit on waiting for a thread or a task, never reached when it passes.
LIMIT = 10.0
BUG_CLAUSE = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)

T = TypeVar("T")


class Script:
    """The server's end of a fake network stream: frames it sends, and frames it was sent."""

    def __init__(self) -> None:
        self._server = Wire(ConnectionType.SERVER)
        self.written: bytearray = bytearray()
        self.closes: int = 0
        self._interrupt: BaseException | None = None

    def interrupt_next_write(self, interrupt: BaseException) -> None:
        """Make the next write raise ``interrupt``, as one arriving during it would."""
        self._interrupt = interrupt

    def _write(self, buffer: bytes) -> None:
        interrupt, self._interrupt = self._interrupt, None
        if interrupt is not None:
            raise interrupt
        self.written += buffer

    def text(self, *messages: str) -> None:
        """Send each message as one text frame, in order."""
        for message in messages:
            self._push(self._server.send(TextMessage(data=message)))

    def close_frame(self, code: int, reason: str) -> None:
        """Send a close frame with ``code`` and ``reason``."""
        self._push(self._server.send(CloseConnection(code=code, reason=reason)))

    def fail(self) -> None:
        """Make the next read fail, as a reset connection does."""
        self._push(httpcore2.ReadError("connection reset"))

    def received(self) -> list[Event]:
        """Every frame the client wrote, decoded."""
        reader = Wire(ConnectionType.SERVER)
        reader.receive_data(bytes(self.written))
        return list(reader.events())

    def _push(self, item: bytes | Exception) -> None:
        raise NotImplementedError


class SyncStream(Script):
    """A network stream for ``Client``: each read blocks until the script gives one."""

    def __init__(self) -> None:
        super().__init__()
        self._reads: queue.Queue[bytes | Exception] = queue.Queue()

    def _push(self, item: bytes | Exception) -> None:
        self._reads.put(item)

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        item = self._reads.get()
        if isinstance(item, Exception):
            raise item
        return item

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._write(buffer)

    def close(self) -> None:
        self.closes += 1
        self._reads.put(b"")

    def get_extra_info(self, info: str) -> object:
        return None


class AsyncStream(Script):
    """A network stream for ``AsyncClient``: each read awaits the script's next one."""

    def __init__(self) -> None:
        super().__init__()
        self._reads: asyncio.Queue[bytes | Exception] = asyncio.Queue()

    def _push(self, item: bytes | Exception) -> None:
        self._reads.put_nowait(item)

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        item = await self._reads.get()
        if isinstance(item, Exception):
            raise item
        return item

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        self._write(buffer)

    async def aclose(self) -> None:
        self.closes += 1
        self._reads.put_nowait(b"")


class HeldClock:
    """A clock whose waits never end on their own; ``entered`` is set once one has started.

    Its time moves only by the waits that returned, which ``finished`` lists.
    """

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.finished: list[float] = []
        self._released = threading.Event()

    def now(self) -> float:
        return 1_700_000_000.0 + sum(self.finished)

    def sleep(self, seconds: float) -> None:
        self.entered.set()
        self._released.wait()
        self.finished.append(seconds)

    async def asleep(self, seconds: float) -> None:
        self.entered.set()
        await asyncio.Event().wait()

    def release(self) -> None:
        """Let the blocking waits return, so their threads end; time doesn't move."""
        self._released.set()


@dataclass
class Peer:
    """A client's state, the stream its opening gets, and the requests its client sent."""

    state: ClientState
    stream: SyncStream | AsyncStream
    sent: list[httpx2.Request]


class StalledWrites(SyncStream):
    """A ``Client`` stream whose peer stopped reading once ``stalled`` is set: no write fits.

    A write with a timeout raises ``WriteTimeout``, as httpcore2's stream does once the
    timeout passes, at once here. One with no timeout would wait for as long as the peer
    stalls, so the case fails instead.
    """

    def __init__(self) -> None:
        super().__init__()
        self.stalled = False
        self.timeouts: list[float | None] = []

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        if not self.stalled:
            super().write(buffer, timeout)
            return
        self.timeouts.append(timeout)
        if timeout is None:
            msg = "a write with no timeout waits for as long as the peer stalls"
            raise AssertionError(msg)
        raise httpcore2.WriteTimeout("timed out")


class AsyncStalledWrites(AsyncStream):
    """``StalledWrites`` for an ``AsyncClient``: a write with no timeout waits ``LIMIT``.

    No caller's bound can end that wait, since the close a cancellation starts writes to the
    same peer, so it fails the case at ``LIMIT`` rather than hanging it.
    """

    def __init__(self) -> None:
        super().__init__()
        self.stalled = False
        self.timeouts: list[float | None] = []

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        if not self.stalled:
            await super().write(buffer, timeout)
            return
        self.timeouts.append(timeout)
        if timeout is None:
            await asyncio.sleep(LIMIT)
            msg = "a write with no timeout waits for as long as the peer stalls"
            raise AssertionError(msg)
        raise httpcore2.WriteTimeout("timed out")


class FailingWrites(AsyncStream):
    """An ``AsyncClient`` stream whose writes fail once ``failing`` is set; reads still wait."""

    def __init__(self) -> None:
        super().__init__()
        self.failing = False

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 -- httpcore2's AsyncNetworkStream signature
        if self.failing:
            raise httpcore2.WriteError("synthetic")
        await super().write(buffer, timeout)


def peer(
    kind: Kind,
    *,
    status: int = 101,
    clock: Clock | None = None,
    stream: SyncStream | AsyncStream | None = None,
) -> Peer:
    """Build a logged-in client of ``kind`` whose openings get ``status``, and on 101 a stream."""
    if stream is None:
        stream = SyncStream() if kind == "sync" else AsyncStream()
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        if status != 101:
            return httpx2.Response(status, json={"detail": "refused"})
        return httpx2.Response(
            101, headers={"Sec-WebSocket-Protocol": "bearer"}, extensions={"network_stream": stream}
        )

    client = build_client(Client if kind == "sync" else AsyncClient, handler=handler)
    if clock is not None:
        client._state.set_clock(clock)
    return Peer(client._state, stream, sent)


def run(kind: Kind, state: ClientState, routine: Routine[T]) -> T:
    if kind == "sync":
        return run_sync(state, routine)
    return asyncio.run(run_async(state, routine))


@pytest.fixture
def held_clock() -> Iterator[HeldClock]:
    clock = HeldClock()
    yield clock
    clock.release()


def opened(state: ClientState) -> Routine[Connection]:
    """Open the stream as an area would: built by the request path, judged by it if refused."""
    request = build_request(state, "GET", STREAM_URL, params=None, json=None, data=None)
    answer = yield from open_connection(request, SUBPROTOCOLS)
    if isinstance(answer, httpx2.Response):
        json_result(answer, method="GET", url=STREAM_URL, empty_ok=False)
        msg = f"a {answer.status_code} answer opened nothing"
        raise AssertionError(msg)
    return answer


# Opening


@pytest.mark.parametrize("kind", KINDS)
def test_the_opening_goes_through_the_clients_httpx2_client_offering_the_subprotocols(
    kind: Kind,
):
    side = peer(kind)

    def routine() -> Routine[Connection]:
        connection = yield from opened(side.state)
        yield from close_connection(connection, 1000, "")
        return connection

    connection = run(kind, side.state, routine())

    assert isinstance(connection, SyncConnection if kind == "sync" else AsyncConnection)
    [request] = side.sent
    assert (request.method, str(request.url)) == ("GET", STREAM_URL)
    assert request.headers["Sec-WebSocket-Protocol"] == "bearer, sample-access-token"
    assert request.headers["Upgrade"] == "websocket"
    assert request.headers.get_list("Connection") == ["Upgrade"]
    assert request.headers["Sec-WebSocket-Version"] == "13"
    assert len(request.headers["Sec-WebSocket-Key"]) == 24
    assert request.headers["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert request.headers["User-Agent"] == USER_AGENT
    bound = request_timeout(side.state.get(RequestSettings), side.state.http)
    assert request.extensions["timeout"] == bound.as_dict()


@pytest.mark.parametrize("kind", KINDS)
def test_a_refused_opening_raises_the_request_paths_failure_class(kind: Kind):
    side = peer(kind, status=403)

    with pytest.raises(RequestRefusedError) as raised:
        run(kind, side.state, opened(side.state))

    assert (raised.value.status, raised.value.body) == (403, {"detail": "refused"})
    assert side.stream.written == bytearray()


@pytest.mark.parametrize("kind", KINDS)
def test_an_opening_that_fails_in_transport_raises_httpx2s_failure_into_the_routine(kind: Kind):
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    state = build_client(Client if kind == "sync" else AsyncClient, handler=handler)._state

    def routine() -> Routine[str]:
        try:
            yield from opened(state)
        except httpx2.ConnectError as exc:
            return type(exc).__name__
        return "opened"

    assert run(kind, state, routine()) == "ConnectError"


@pytest.mark.parametrize("kind", KINDS)
def test_a_101_without_a_network_stream_raises_httpx2s_protocol_error_into_the_routine(
    kind: Kind,
):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(101)

    state = build_client(Client if kind == "sync" else AsyncClient, handler=handler)._state

    def routine() -> Routine[str]:
        try:
            yield from opened(state)
        except httpx2.ProtocolError as exc:
            return str(exc)
        return "opened"

    assert run(kind, state, routine()) == (
        "the 101 answer has no network stream to carry the WebSocket"
    )


@pytest.mark.parametrize("kind", KINDS)
def test_an_opening_answered_with_a_redirect_returns_it_and_sends_nothing_to_its_location(
    kind: Kind,
):
    # GIVEN an opening answered 302 to another host, on a client that follows redirects
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        if request.url.host == "stream.example.test":
            return httpx2.Response(302, headers={"Location": "wss://elsewhere.example.test/"})
        return httpx2.Response(403)

    state = build_client(Client if kind == "sync" else AsyncClient, handler=handler)._state

    def routine() -> Routine[int]:
        request = build_request(state, "GET", STREAM_URL, params=None, json=None, data=None)
        answer = yield from open_connection(request, SUBPROTOCOLS)
        assert isinstance(answer, httpx2.Response)
        return answer.status_code

    # THEN the 302 is the answer, and the subprotocols, the access token among them, went
    # only to the stream's address
    assert run(kind, state, routine()) == 302
    assert [str(request.url) for request in sent] == [STREAM_URL]


class Body(httpx2.SyncByteStream, httpx2.AsyncByteStream):
    """A 101's body that counts its closes; a mock transport's own body arrives closed."""

    def __init__(self) -> None:
        self.closes = 0

    def __iter__(self) -> Iterator[bytes]:
        yield b""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b""

    def close(self) -> None:
        self.closes += 1

    async def aclose(self) -> None:
        self.closes += 1


def opening_with_body(kind: Kind) -> tuple[ClientState, SyncStream | AsyncStream, Body]:
    """A logged-in client of ``kind`` whose opening gets a 101 with a ``Body``."""
    stream = SyncStream() if kind == "sync" else AsyncStream()
    body = Body()

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(101, stream=body, extensions={"network_stream": stream})

    client = build_client(Client if kind == "sync" else AsyncClient, handler=handler)
    return client._state, stream, body


def test_a_client_connection_that_fails_to_build_closes_the_101_and_its_receive_thread(
    monkeypatch: pytest.MonkeyPatch,
):
    # GIVEN a 101 whose connection can't start its pump thread, as when threads run out,
    # after httpx2's session has started its receive thread, which isn't a daemon
    state, stream, body = opening_with_body("sync")
    assert isinstance(stream, SyncStream)
    started: list[threading.Thread] = []
    start = threading.Thread.start

    def refuse_the_pump(thread: threading.Thread) -> None:
        if thread.name == "greenrobin-stocks-pump":
            raise RuntimeError("can't start new thread")
        started.append(thread)
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", refuse_the_pump)
    try:
        with pytest.raises(RuntimeError, match="can't start new thread"):
            run("sync", state, opened(state))

        # THEN the 101 is closed and the receive thread has ended
        assert body.closes == 1
        [receiver] = [thread for thread in started if "_background_receive" in thread.name]
        assert not receiver.is_alive()
    finally:
        # Ends a read left blocked, so a failing run doesn't keep the process alive.
        stream.close()


def test_an_asyncclient_connection_that_fails_to_build_closes_the_101(
    monkeypatch: pytest.MonkeyPatch,
):
    # GIVEN a 101 whose connection fails as it's built, before its holder task, which runs
    # httpx2's receive, exists
    state, _, body = opening_with_body("async")

    def refuse(*args: object, **kwargs: object) -> object:
        raise RuntimeError("no session")

    monkeypatch.setattr(connection_module, "AsyncWebSocketSession", refuse)

    with pytest.raises(RuntimeError, match="no session"):
        run("async", state, opened(state))

    # THEN the 101 is closed
    assert body.closes == 1


# Messages


@pytest.mark.parametrize("kind", KINDS)
def test_messages_arrive_one_at_a_time_in_the_order_sent(kind: Kind, held_clock: HeldClock):
    side = peer(kind, clock=held_clock)
    side.stream.text("first", "second", "third")

    def routine() -> Routine[list[str | Quiet]]:
        connection = yield from opened(side.state)
        got: list[str | Quiet] = []
        for _ in range(3):
            got.append((yield from receive_message(connection, BOUND)))  # noqa: PERF401 -- a comprehension can't yield
        yield from close_connection(connection, 1000, "")
        return got

    assert run(kind, side.state, routine()) == ["first", "second", "third"]


@pytest.mark.parametrize("kind", KINDS)
def test_a_send_writes_one_text_frame(kind: Kind):
    side = peer(kind)

    def routine() -> Routine[None]:
        connection = yield from opened(side.state)
        yield from send_message(connection, '{"type":"KEEPALIVE","channel":0}')
        yield from close_connection(connection, 1000, "")

    run(kind, side.state, routine())

    assert side.stream.received()[0] == TextMessage(data='{"type":"KEEPALIVE","channel":0}')


@pytest.mark.parametrize("kind", KINDS)
def test_a_wait_with_no_message_is_silent_after_the_bound_on_the_client_clock(kind: Kind):
    clock = FakeClock()
    side = peer(kind, clock=clock)
    hour = 3600.0
    start, started = clock.now(), time.monotonic()

    def routine() -> Routine[str | Quiet]:
        connection = yield from opened(side.state)
        answer = yield from receive_message(connection, hour)
        yield from close_connection(connection, 1000, "")
        return answer

    assert run(kind, side.state, routine()) is Quiet.SILENT
    assert clock.now() - start == pytest.approx(hour)
    assert time.monotonic() - started < LIMIT


@pytest.mark.parametrize("kind", KINDS)
def test_a_periodic_send_is_a_send_after_each_silent_wait(kind: Kind):
    clock = FakeClock()
    side = peer(kind, clock=clock)
    start = clock.now()

    def routine() -> Routine[None]:
        connection = yield from opened(side.state)
        for _ in range(2):
            if (yield from receive_message(connection, BOUND)) is Quiet.SILENT:
                yield from send_message(connection, "KEEPALIVE")
        yield from close_connection(connection, 1000, "")

    run(kind, side.state, routine())

    assert side.stream.received()[:2] == [TextMessage(data="KEEPALIVE")] * 2
    assert clock.now() - start == pytest.approx(2 * BOUND)


# What the server sent before a wait ends it before the bound, on a clock that waits not at all

# The case runs this many times on each driver: the bound and the message race, so a
# wait that let the bound win could still pass once by luck.
RUNS = 25


def _waits_until_silent(state: ClientState, count: int) -> Routine[list[object]]:
    """Open, then wait ``count`` times; each answer or raised failure's class is listed."""
    connection = yield from opened(state)
    got: list[object] = []
    for _ in range(count):
        try:
            got.append((yield from receive_message(connection, BOUND)))
        except (WebSocketDisconnect, WebSocketNetworkError) as exc:
            got.append(type(exc))
    yield from close_connection(connection, 1000, "")
    return got


@pytest.mark.parametrize("kind", KINDS)
def test_on_fake_clock_messages_sent_before_the_waits_come_in_order_then_silence(kind: Kind):
    for _ in range(RUNS):
        clock = FakeClock()
        side = peer(kind, clock=clock)
        side.stream.text("first", "second", "third")
        start = clock.now()

        got = run(kind, side.state, _waits_until_silent(side.state, 4))

        assert got == ["first", "second", "third", Quiet.SILENT]
        assert clock.now() - start == pytest.approx(BOUND)


@pytest.mark.parametrize("kind", KINDS)
def test_on_fake_clock_a_close_sent_before_the_wait_raises_rather_than_falls_silent(
    kind: Kind,
):
    for _ in range(RUNS):
        clock = FakeClock()
        side = peer(kind, clock=clock)
        side.stream.text("last")
        side.stream.close_frame(4001, "session revoked")

        got = run(kind, side.state, _waits_until_silent(side.state, 2))

        assert got == ["last", WebSocketDisconnect]
        assert clock.waits == []


@pytest.mark.parametrize("kind", KINDS)
def test_on_fake_clock_a_failure_before_the_wait_raises_rather_than_falls_silent(kind: Kind):
    for _ in range(RUNS):
        clock = FakeClock()
        side = peer(kind, clock=clock)
        side.stream.text("last")
        side.stream.fail()

        got = run(kind, side.state, _waits_until_silent(side.state, 2))

        assert got == ["last", WebSocketNetworkError]
        assert clock.waits == []


# Ends


@pytest.mark.parametrize("kind", KINDS)
def test_closing_sends_the_code_and_reason_once_and_later_waits_are_stopped(kind: Kind):
    side = peer(kind)

    def routine() -> Routine[str | Quiet]:
        connection = yield from opened(side.state)
        yield from close_connection(connection, 4000, "done")
        yield from close_connection(connection, 1000, "again")
        return (yield from receive_message(connection, BOUND))

    assert run(kind, side.state, routine()) is Quiet.STOPPED
    assert side.stream.received() == [CloseConnection(code=4000, reason="done")]
    assert side.stream.closes >= 1


@pytest.mark.parametrize("kind", KINDS)
def test_a_close_from_the_server_raises_its_code_and_reason_after_the_messages_before_it(
    kind: Kind, held_clock: HeldClock
):
    side = peer(kind, clock=held_clock)
    side.stream.text("last")
    side.stream.close_frame(4001, "session revoked")

    def routine() -> Routine[tuple[str | Quiet, list[tuple[int, str]]]]:
        connection = yield from opened(side.state)
        message = yield from receive_message(connection, BOUND)
        ends: list[tuple[int, str]] = []
        for _ in range(2):
            try:
                yield from receive_message(connection, BOUND)
            except WebSocketDisconnect as exc:
                ends.append((exc.code, exc.reason))
        yield from close_connection(connection, 1000, "")
        return message, ends

    message, ends = run(kind, side.state, routine())

    assert message == "last"
    assert ends == [(4001, "session revoked")] * 2


@pytest.mark.parametrize("kind", KINDS)
def test_a_transport_error_raises_a_network_error(kind: Kind, held_clock: HeldClock):
    side = peer(kind, clock=held_clock)
    side.stream.fail()

    def routine() -> Routine[str]:
        connection = yield from opened(side.state)
        try:
            yield from receive_message(connection, BOUND)
        except WebSocketNetworkError as exc:
            return type(exc).__name__
        finally:
            yield from close_connection(connection, 1000, "")
        return "no error"

    assert run(kind, side.state, routine()) == "WebSocketNetworkError"


def _write_bound(state: ClientState) -> float | None:
    return request_timeout(state.get(RequestSettings), state.http).write


def test_a_clients_send_the_peer_never_takes_fails_at_the_write_bound_and_later_waits_raise():
    stream = StalledWrites()
    side = peer("sync", stream=stream)
    connection = run_sync(side.state, opened(side.state))
    stream.stalled = True
    later: list[object] = []

    def wait() -> None:
        try:
            later.append(run_sync(side.state, receive_message(connection, BOUND)))
        except WebSocketNetworkError as exc:
            later.append(type(exc))

    try:
        with pytest.raises(WebSocketNetworkError):
            run_sync(side.state, send_message(connection, '{"type":"KEEPALIVE","channel":0}'))
        waiter = threading.Thread(target=wait, daemon=True)
        waiter.start()
        waiter.join(LIMIT)
    finally:
        # Ends httpx2's receive thread, which isn't a daemon, even when the case fails.
        run_sync(side.state, close_connection(connection, 1000, ""))

    assert later == [WebSocketNetworkError]
    assert stream.timeouts
    assert set(stream.timeouts) == {_write_bound(side.state)}
    assert stream.closes >= 1


def test_closing_a_clients_connection_whose_peer_takes_no_writes_ends_at_the_write_bound():
    stream = StalledWrites()
    side = peer("sync", stream=stream)
    connection = run_sync(side.state, opened(side.state))
    stream.stalled = True

    run_sync(side.state, close_connection(connection, 1000, ""))

    assert stream.timeouts == [_write_bound(side.state)]
    assert stream.closes >= 1


@pytest.fixture
def silent_peer() -> Iterator[tuple[str, int]]:
    """A loopback server that accepts one connection, then neither reads nor closes.

    Yields its address. It closes its end on teardown, which ends a read left blocked, so a
    failing run doesn't keep the process alive.
    """
    listener = socket.create_server(("127.0.0.1", 0))
    accepted: list[socket.socket] = []
    server = threading.Thread(target=lambda: accepted.append(listener.accept()[0]), daemon=True)
    server.start()
    try:
        yield "127.0.0.1", listener.getsockname()[1]
    finally:
        server.join(LIMIT)
        for peer_end in accepted:
            peer_end.close()
        listener.close()


def _in_recv(stream: httpcore2.NetworkStream) -> bool:
    """Whether a thread is blocked in the ``recv`` call of httpcore2's sync ``stream``.

    A thread whose innermost frame is on that line is inside the call: CPython hands the GIL
    to another thread at calls and loop jumps, not between the loads before ``recv``, and
    ``recv`` releases it while it waits.
    """
    read = type(stream).read.__code__
    return any(
        frame.f_code is read and ".recv(" in linecache.getline(read.co_filename, frame.f_lineno)
        for frame in sys._current_frames().values()
    )


def test_closing_a_clients_connection_whose_peer_went_silent_ends_httpx2s_read(
    silent_peer: tuple[str, int],
):
    # GIVEN httpx2's read, on a thread that isn't a daemon, blocked on a peer that sends
    # nothing, over httpcore2's own network stream: the suite's mock stands in for httpx2's
    # transport, so the 101 that would carry the stream is built here
    before = set(threading.enumerate())
    stream = httpcore2.SyncBackend().connect_tcp(*silent_peer)
    connection = SyncConnection(stream, httpx2.Response(101), write_timeout=None)
    deadline = time.monotonic() + LIMIT
    while not _in_recv(stream):
        assert time.monotonic() < deadline, (
            "no thread reached the .recv( line of httpcore2's SyncStream.read: either httpx2's"
            " read never started, or httpcore2's read changed shape (see _in_recv)"
        )
        time.sleep(0.01)
    holding = [t for t in threading.enumerate() if t not in before and not t.daemon]
    assert holding, "no thread that would hold the process at exit reads the stream"

    # WHEN the connection is closed
    connection.close(1000, "")

    # THEN every thread it started that would hold the process at exit has ended
    for thread in holding:
        thread.join(LIMIT)
    assert [thread.name for thread in holding if thread.is_alive()] == []


def test_an_async_send_the_peer_never_takes_fails_at_the_write_bound_and_later_waits_raise():
    stream = AsyncStalledWrites()
    side = peer("async", stream=stream)

    def routine() -> Routine[list[object]]:
        connection = yield from opened(side.state)
        stream.stalled = True
        outcomes: list[object] = []
        try:
            try:
                yield from send_message(connection, '{"type":"KEEPALIVE","channel":0}')
            except WebSocketNetworkError as exc:
                outcomes.append(type(exc))
            try:
                outcomes.append((yield from receive_message(connection, BOUND)))
            except WebSocketNetworkError as exc:
                outcomes.append(type(exc))
        finally:
            yield from close_connection(connection, 1000, "")
        return outcomes

    assert asyncio.run(run_async(side.state, routine())) == [
        WebSocketNetworkError,
        WebSocketNetworkError,
    ]
    assert stream.timeouts
    assert set(stream.timeouts) == {_write_bound(side.state)}
    assert stream.closes >= 1


def test_closing_an_async_connection_whose_peer_takes_no_writes_ends_at_the_write_bound():
    stream = AsyncStalledWrites()
    side = peer("async", stream=stream)

    def routine() -> Routine[None]:
        connection = yield from opened(side.state)
        stream.stalled = True
        yield from close_connection(connection, 1000, "")

    asyncio.run(run_async(side.state, routine()))

    assert stream.timeouts == [_write_bound(side.state)]
    assert stream.closes >= 1


@pytest.mark.parametrize("read_first", [True, False], ids=["while-a-read-waits", "before-any-read"])
def test_an_async_send_that_fails_raises_and_so_does_the_next_wait(read_first: bool):
    # GIVEN an AsyncClient connection whose peer sends nothing
    stream = FailingWrites()
    side = peer("async", stream=stream)

    def routine() -> Routine[list[object]]:
        connection = yield from opened(side.state)
        if read_first:
            # A wait that ends at its bound leaves httpx2's read pending.
            assert (yield from receive_message(connection, BOUND)) is Quiet.SILENT
        stream.failing = True
        outcomes: list[object] = []
        try:
            # WHEN a send fails on the transport
            try:
                yield from send_message(connection, '{"type":"KEEPALIVE","channel":0}')
            except WebSocketNetworkError as exc:
                outcomes.append(type(exc))
            try:
                outcomes.append((yield from receive_message(connection, BOUND)))
            except WebSocketNetworkError as exc:
                outcomes.append(type(exc))
        finally:
            stream.failing = False
            yield from close_connection(connection, 1000, "")
        return outcomes

    async def bounded() -> list[object]:
        return await asyncio.wait_for(run_async(side.state, routine()), LIMIT)

    # THEN the send raises, and so does the next wait, rather than waiting out its bound
    assert asyncio.run(bounded()) == [WebSocketNetworkError, WebSocketNetworkError]
    assert stream.closes >= 1


# Stop and cancellation


def test_a_stop_from_another_thread_ends_a_pending_wait_with_no_message_and_no_clock_advance(
    held_clock: HeldClock,
):
    side = peer("sync", clock=held_clock)
    connection = run_sync(side.state, opened(side.state))
    answers: list[str | Quiet] = []
    waiter = threading.Thread(
        target=lambda: answers.append(run_sync(side.state, receive_message(connection, BOUND))),
        daemon=True,
    )
    start = held_clock.now()

    waiter.start()
    assert held_clock.entered.wait(LIMIT)
    connection.stop()
    waiter.join(LIMIT)

    assert answers == [Quiet.STOPPED]
    assert (held_clock.finished, held_clock.now()) == ([], start)
    assert run_sync(side.state, receive_message(connection, BOUND)) is Quiet.STOPPED
    run_sync(side.state, close_connection(connection, 1000, ""))


async def _wait_until(event: threading.Event) -> None:
    deadline = time.monotonic() + LIMIT
    while not event.is_set():
        assert time.monotonic() < deadline
        await asyncio.sleep(0)


def test_a_stop_from_another_task_ends_a_pending_wait_with_no_message_and_no_clock_advance(
    held_clock: HeldClock,
):
    side = peer("async", clock=held_clock)
    start = held_clock.now()

    async def scenario() -> tuple[str | Quiet, str | Quiet]:
        connection = await run_async(side.state, opened(side.state))
        waiter = asyncio.create_task(run_async(side.state, receive_message(connection, BOUND)))
        await _wait_until(held_clock.entered)
        connection.stop()
        stopped = await asyncio.wait_for(waiter, LIMIT)
        later = await run_async(side.state, receive_message(connection, BOUND))
        await run_async(side.state, close_connection(connection, 1000, ""))
        return stopped, later

    assert asyncio.run(scenario()) == (Quiet.STOPPED, Quiet.STOPPED)
    assert (held_clock.finished, held_clock.now()) == ([], start)


# A wait or a send never closes the connection: its holder does (the stream's owner, whose
# closing on each of these interrupts tests/streaming/test_owner.py proves).


def test_cancelling_the_awaiting_task_propagates_and_leaves_the_connection_open(
    held_clock: HeldClock,
):
    side = peer("async", clock=held_clock)

    async def scenario() -> None:
        connection = await run_async(side.state, opened(side.state))
        waiter = asyncio.create_task(run_async(side.state, receive_message(connection, BOUND)))
        await _wait_until(held_clock.entered)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert side.stream.received() == []
        assert not connection.stopped
        await run_async(side.state, close_connection(connection, 1000, ""))
        assert side.stream.received() == [CloseConnection(code=1000, reason="")]

    asyncio.run(scenario())


def _send_interrupted(
    side: Peer, interrupt: BaseException, held: list[Connection]
) -> Routine[None]:
    connection = yield from opened(side.state)
    held.append(connection)
    side.stream.interrupt_next_write(interrupt)
    yield from send_message(connection, '{"type":"KEEPALIVE","channel":0}')


def test_an_interrupt_during_a_send_propagates_and_leaves_the_connection_open():
    side = peer("sync")
    held: list[Connection] = []

    with pytest.raises(KeyboardInterrupt):
        run_sync(side.state, _send_interrupted(side, KeyboardInterrupt(), held))

    [connection] = held
    assert side.stream.received() == []
    assert not connection.stopped
    run_sync(side.state, close_connection(connection, 1000, ""))
    assert side.stream.received() == [CloseConnection(code=1000, reason="")]


def test_a_cancellation_during_a_send_propagates_and_leaves_the_connection_open():
    side = peer("async")
    held: list[Connection] = []

    async def scenario() -> None:
        with pytest.raises(asyncio.CancelledError):
            await run_async(side.state, _send_interrupted(side, asyncio.CancelledError(), held))
        [connection] = held
        # Checked before the loop ends, whose shutdown would cancel the holder task.
        assert side.stream.received() == []
        assert not connection.stopped
        await run_async(side.state, close_connection(connection, 1000, ""))
        assert side.stream.received() == [CloseConnection(code=1000, reason="")]

    asyncio.run(scenario())


@pytest.mark.skipif(not hasattr(signal, "pthread_kill"), reason="needs POSIX signals")
def test_an_interrupt_during_a_pending_wait_propagates_and_leaves_the_connection_open(
    held_clock: HeldClock,
):
    if threading.current_thread() is not threading.main_thread():
        pytest.skip("a signal interrupts the main thread only")
    side = peer("sync", clock=held_clock)
    connection = run_sync(side.state, opened(side.state))
    main = threading.main_thread().ident
    assert main is not None

    rendezvous: list[bool] = []
    done = threading.Event()

    def interrupt() -> None:
        rendezvous.append(held_clock.entered.wait(LIMIT))
        # Signals even when the wait never began, so the case fails instead of hanging, but
        # not once the case has returned: the signal would land in a later test.
        if not done.is_set():
            signal.pthread_kill(main, signal.SIGINT)

    def raise_interrupt(signum: int, frame: FrameType | None) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGINT, raise_interrupt)
    interrupter = threading.Thread(target=interrupt)
    try:
        interrupter.start()
        with pytest.raises(KeyboardInterrupt):
            run_sync(side.state, receive_message(connection, BOUND))
    finally:
        done.set()
        interrupter.join(LIMIT)
        signal.signal(signal.SIGINT, previous)

    assert rendezvous == [True]
    assert side.stream.received() == []
    assert not connection.stopped
    run_sync(side.state, close_connection(connection, 1000, ""))
    assert side.stream.received() == [CloseConnection(code=1000, reason="")]


# A connection belongs to the driver that opened it


def test_the_async_driver_refuses_a_clients_connection():
    side = peer("sync")
    connection = run_sync(side.state, opened(side.state))
    async_state = peer("async").state

    try:
        with pytest.raises(TypeError, match="AsyncClient") as raised:
            asyncio.run(run_async(async_state, receive_message(connection, BOUND)))
        assert str(raised.value) == (
            f"the async driver needs a connection an AsyncClient opened; {BUG_CLAUSE}"
        )
    finally:
        run_sync(side.state, close_connection(connection, 1000, ""))


def test_the_sync_driver_refuses_an_async_clients_connection():
    side = peer("async")
    sync_state = peer("sync").state

    async def scenario() -> None:
        connection = await run_async(side.state, opened(side.state))
        try:
            with pytest.raises(TypeError, match="a Client opened") as raised:
                run_sync(sync_state, send_message(connection, "x"))
            assert str(raised.value) == (
                f"the sync driver needs a connection a Client opened; {BUG_CLAUSE}"
            )
        finally:
            await run_async(side.state, close_connection(connection, 1000, ""))

    asyncio.run(scenario())
