"""Long-lived WebSocket connections, which the connection effects open, use and close.

An opening sends the routine's request, a GET built on the client's httpx2 client, with the
WebSocket handshake headers added, so the request keeps its own headers and bound. On 101
the answer is a connection of the driver's kind; on any other status it is the response,
read and closed, for the routine to judge. A redirect is that response too, never followed,
whatever the httpx2 client's setting: the subprotocols may carry a credential, and httpx2
drops only ``Authorization`` and ``Cookie`` when it follows a redirect to another host.
httpx2's own ping keepalive is off: liveness is the routine's bounded wait on the client's
clock, and a periodic message is the routine's send after a silent wait.

A connection hands its received text messages to waits one at a time, in order. A wait
ends with the next message; with ``Quiet.SILENT`` once its bound has passed on the client's
clock; with ``Quiet.STOPPED`` once the connection is stopped or closed; or by raising
httpx2's ``WebSocketDisconnect`` (the server closed it, with its code and reason, or httpx2
closed it for a message over ``MAX_MESSAGE_BYTES``, which ``closed_over_bound`` tells),
``WebSocketNetworkError`` (the transport failed) or ``WebSocketInvalidTypeReceived`` (the
server sent a frame that isn't text), again on each later wait. ``stop`` may come from
another thread (``SyncConnection``) or task (``AsyncConnection``), and ``stopped`` tells
that a stop or a close ran. A wait or a send never closes the connection itself, whatever
it raises: its holder closes it. Nothing here logs.

The bound starts only once the wire is quiet: httpx2's session is reading its network
stream with every message it read before handed on. So whatever the server sent before
the wait began, a message, a close or a failure, ends the wait before the bound does, even
on a clock whose waits end at once.
"""

import asyncio
import base64
import collections
import contextlib
import enum
import secrets
import socket
import threading
from collections.abc import Sequence
from typing import Any, Protocol, TypeAlias, cast

import httpcore2
import httpx2
from httpx2.websockets import (
    AsyncWebSocketSession,
    HTTPXWSException,
    WebSocketDisconnect,
    WebSocketNetworkError,
    WebSocketSession,
)

from greenrobin_stocks._core.clock import Clock

SWITCHING_PROTOCOLS = 101
NORMAL_CLOSURE = 1000

# The largest message a connection reads. A quote event with the fields the stream asks for
# takes about 200 bytes, so a batch of 5,000 fits, where httpx2's default of 64 KiB holds
# about 300. httpx2 also reads the network stream in chunks of this size, which is why it
# isn't larger.
MAX_MESSAGE_BYTES = 1024 * 1024
# The close httpx2 sends, and reports as a WebSocketDisconnect, for a message over its bound.
_OVER_BOUND = (1009, "Message too big")

# A sync wait's bound is slept in steps of at most this many seconds: a clock's sleep
# can't be interrupted, so a wait that a message or a stop ended frees its timer thread
# within one step rather than at the bound.
_TIMER_STEP = 1.0
# How often the sync pump looks at httpx2's queue while the session isn't reading: a
# server close or a failure reaches the queue with no read after it to wake the pump.
_PUMP_POLL = 0.05


class Quiet(enum.Enum):
    """How a wait for the next message ended without one."""

    SILENT = enum.auto()
    """The bound passed on the client's clock."""
    STOPPED = enum.auto()
    """The connection was stopped or closed."""


Received: TypeAlias = str | Quiet
_Item: TypeAlias = str | Exception


def handshake_headers(subprotocols: Sequence[str]) -> dict[str, str]:
    """Return the WebSocket handshake headers offering ``subprotocols``, in order.

    Args:
        subprotocols: The subprotocols to offer; none sends no ``Sec-WebSocket-Protocol``.

    Returns:
        The headers, ``Connection`` among them, to set over the request's own.
    """
    headers = {
        "Connection": "Upgrade",
        "Upgrade": "websocket",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": base64.b64encode(secrets.token_bytes(16)).decode("ascii"),
    }
    if subprotocols:
        headers["Sec-WebSocket-Protocol"] = ", ".join(subprotocols)
    return headers


def closed_over_bound(failure: HTTPXWSException) -> bool:
    """Tell whether httpx2 closed the connection itself, for a message over the bound.

    httpx2 reports that close as a ``WebSocketDisconnect``, as it reports the server's, so
    it is told by httpx2's code and reason: a server close with that same reason reads as
    httpx2's too.

    Args:
        failure: What a wait raised.

    Returns:
        ``True`` for httpx2's own close after a message over ``MAX_MESSAGE_BYTES``.
    """
    return isinstance(failure, WebSocketDisconnect) and (failure.code, failure.reason) == (
        _OVER_BOUND
    )


def _take(item: _Item) -> str:
    if isinstance(item, Exception):
        raise item
    return item


class _SyncStream(Protocol):
    def read(self, max_bytes: int, timeout: float | None = None) -> bytes: ...
    def write(self, buffer: bytes, timeout: float | None = None) -> None: ...
    def close(self) -> None: ...
    def get_extra_info(self, info: str) -> Any: ...


class _AsyncStream(Protocol):
    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes: ...  # noqa: ASYNC109 -- httpcore2's network stream signature
    async def write(self, buffer: bytes, timeout: float | None = None) -> None: ...  # noqa: ASYNC109 -- httpcore2's network stream signature
    async def aclose(self) -> None: ...


class _SyncReads:
    """The network stream as httpx2's session reads it, counting each read under ``changed``."""

    def __init__(self, stream: _SyncStream, write_timeout: float | None) -> None:
        self.changed = threading.Condition()
        self.reading = False
        self.reads = 0
        self._stream = stream
        self._write_timeout = write_timeout

    def _mark(self, *, reading: bool) -> None:
        with self.changed:
            self.reading = reading
            self.reads += reading
            self.changed.notify_all()

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        """Read from the stream, marked as reading while it waits."""
        self._mark(reading=True)
        try:
            return self._stream.read(max_bytes, timeout)
        finally:
            self._mark(reading=False)

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        """Write to the stream within ``timeout``, else the write timeout it was given.

        httpx2's session writes with no timeout, so a peer that stops reading would hold
        the writing thread for as long as it stalls. A write that times out raises
        ``WriteError``, which the session handles: a send closes the session and raises
        ``WebSocketNetworkError``, and a close goes on to release the stream.
        """
        try:
            self._stream.write(buffer, self._write_timeout if timeout is None else timeout)
        except httpcore2.WriteTimeout as exc:
            raise httpcore2.WriteError(str(exc)) from exc

    def close(self) -> None:
        """Shut the stream's socket down, then close the stream.

        httpx2's session reads on a worker thread that isn't a daemon, so the interpreter
        waits for it at exit, and closing a socket doesn't end a read another thread is
        blocked in. Without the shutdown, a peer gone silent would hold that read, and the
        process, until it sends or closes TCP. A socket already closed is left as it is.
        """
        sock = self._stream.get_extra_info("socket")
        if isinstance(sock, socket.socket):
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
        self._stream.close()


class _AsyncReads:
    """The network stream as httpx2's session reads it, counting movements under ``changes``.

    ``changes`` counts each change of reading here and each end of the holder's wait on the
    session, which ``AsyncConnection._next`` reports through ``holder_moved``: ``_settle``
    needs both to tell that nothing moved.
    """

    def __init__(self, stream: _AsyncStream, write_timeout: float | None) -> None:
        self.reading = False
        self.changes = 0
        self._stream = stream
        self._write_timeout = write_timeout

    def _mark(self, *, reading: bool) -> None:
        self.reading = reading
        self.changes += 1

    def holder_moved(self) -> None:
        """Count one end of the connection's holder task's wait on the session.

        The event is the holder's, not the stream's: it is counted here so that ``changes``
        covers every movement ``_settle`` watches for.
        """
        self.changes += 1

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:  # noqa: ASYNC109 -- httpcore2's network stream signature
        """Read from the stream, marked as reading while it waits."""
        self._mark(reading=True)
        try:
            return await self._stream.read(max_bytes, timeout)
        finally:
            self._mark(reading=False)

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109 -- httpcore2's network stream signature
        """Write to the stream within ``timeout``, else the write timeout it was given.

        As on ``_SyncReads``: httpx2's session writes with no timeout, and a caller's own
        bound can't end a stalled write, since the close its cancellation starts writes to
        the same peer. A write that times out raises ``WriteError``, which the session
        handles as on the sync side.
        """
        try:
            await self._stream.write(buffer, self._write_timeout if timeout is None else timeout)
        except httpcore2.WriteTimeout as exc:
            raise httpcore2.WriteError(str(exc)) from exc

    async def aclose(self) -> None:
        """Close the stream."""
        await self._stream.aclose()


class _Timer:
    """Sleeps a sync wait's bound on the clock in a thread of its own, then wakes the wait."""

    def __init__(self, clock: Clock, seconds: float, changed: threading.Condition) -> None:
        self.fired = False
        self._clock = clock
        self._seconds = seconds
        self._changed = changed
        self._cancelled = threading.Event()
        threading.Thread(target=self._run, name="greenrobin-stocks-timer", daemon=True).start()

    def _run(self) -> None:
        remaining = self._seconds
        while remaining > 0:
            if self._cancelled.is_set():
                return
            step = min(remaining, _TIMER_STEP)
            self._clock.sleep(step)
            remaining -= step
        with self._changed:
            self.fired = True
            self._changed.notify_all()

    def cancel(self) -> None:
        """Stop sleeping after the current step; the wait no longer needs it."""
        self._cancelled.set()


class SyncConnection:
    """An open WebSocket on a ``Client``; any thread may ``stop`` or close it.

    A pump thread moves each received message from httpx2's session to the connection,
    one ahead of the waits, so httpx2's queue keeps bounding what is held. The pump empties
    that queue while the session waits on a read, which is when the wire is quiet.
    """

    def __init__(
        self, stream: _SyncStream, response: httpx2.Response, write_timeout: float | None
    ) -> None:
        """Start a session on ``stream``, the 101 ``response``'s, and pump its messages.

        Each write to ``stream`` that takes longer than ``write_timeout`` seconds fails;
        ``None`` lets it wait for as long as the peer takes.
        """
        self._reads = _SyncReads(stream, write_timeout)
        self._changed = self._reads.changed
        self._response = response
        self._inbox: collections.deque[_Item] = collections.deque()
        self._failure: Exception | None = None
        self._stopped = False
        # Set by the first close to its own release signal, which it sets once it has
        # released the connection; ``None`` until a close begins.
        self._closing: threading.Event | None = None
        # The read under which the pump last found httpx2's queue empty.
        self._drained = -1
        # httpx2 types the stream as httpcore2's class; the wrapper only has its methods.
        self._session = WebSocketSession(
            cast("Any", self._reads),
            response=response,
            max_message_size_bytes=MAX_MESSAGE_BYTES,
            keepalive_ping_interval_seconds=None,
        )
        self._session.__enter__()
        try:
            threading.Thread(target=self._pump, name="greenrobin-stocks-pump", daemon=True).start()
        except BaseException:
            # The session's receive thread is running, and it isn't a daemon: closing ends it.
            self.close(NORMAL_CLOSURE, "")
            raise

    def _pump(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._closing is not None or not self._inbox)
                if self._closing is not None:
                    return
                reads, reading = self._reads.reads, self._reads.reading
            item: _Item
            try:
                item = self._session.receive_text(timeout=0)
            except TimeoutError:
                self._await_reader(reads, reading=reading)
                continue
            except Exception as exc:
                item = exc
            with self._changed:
                self._inbox.append(item)
                self._changed.notify_all()
            if isinstance(item, Exception):
                return

    def _await_reader(self, reads: int, *, reading: bool) -> None:
        def moved() -> bool:
            return (
                self._closing is not None
                or self._reads.reads != reads
                or self._reads.reading != reading
            )

        with self._changed:
            if moved():
                return
            if reading:
                # Every message read before this read began is in httpx2's queue, which
                # was empty: the wire is quiet until this read returns.
                self._drained = reads
                self._changed.notify_all()
                self._changed.wait_for(moved)
            else:
                self._changed.wait_for(moved, timeout=_PUMP_POLL)

    def _quiet(self) -> bool:
        return self._reads.reading and self._drained == self._reads.reads

    def _ready(self) -> Received | None:
        if self._stopped:
            return Quiet.STOPPED
        if self._failure is not None:
            raise self._failure
        if not self._inbox:
            return None
        item = self._inbox.popleft()
        self._changed.notify_all()
        if isinstance(item, Exception):
            self._failure = item
        return _take(item)

    def _wait(self, seconds: float, clock: Clock) -> Received:
        with self._changed:
            timer: _Timer | None = None
            try:
                while True:
                    ready = self._ready()
                    if ready is not None:
                        return ready
                    if timer is None and self._quiet():
                        timer = _Timer(clock, seconds, self._changed)
                    elif timer is not None and timer.fired:
                        return Quiet.SILENT
                    self._changed.wait()
            finally:
                if timer is not None:
                    timer.cancel()

    def receive(self, seconds: float, clock: Clock) -> Received:
        """Wait for the next message, at most ``seconds`` on ``clock`` once the wire is quiet.

        Raises:
            WebSocketDisconnect: The server closed the connection, or httpx2 did for a
                message over ``MAX_MESSAGE_BYTES``.
            WebSocketNetworkError: The transport failed.
            WebSocketInvalidTypeReceived: The server sent a frame that isn't text.
        """
        return self._wait(seconds, clock)

    def send(self, message: str) -> None:
        """Send ``message`` as one text frame.

        Raises:
            WebSocketNetworkError: The write failed, so httpx2 closed the session; every
                later wait raises it too.
            LocalProtocolError: wsproto's, which httpx2 raises unwrapped when the session
                had already closed.
        """
        try:
            self._session.send_text(message)
        except WebSocketNetworkError as exc:
            # httpx2 queues nothing when its own send fails, so a wait would see no end.
            with self._changed:
                self._inbox.append(exc)
                self._changed.notify_all()
            raise

    @property
    def stopped(self) -> bool:
        """Whether ``stop`` or ``close`` has run: every wait now gives ``Quiet.STOPPED``."""
        return self._stopped

    def stop(self) -> None:
        """End a pending wait, and every later one, with ``Quiet.STOPPED``, from any thread."""
        with self._changed:
            self._stopped = True
            self._changed.notify_all()

    def close(self, code: int, reason: str) -> None:
        """Stop, send a close frame with ``code`` and ``reason``, and release the connection.

        Closing again sends nothing: a close from another thread returns once the earlier
        close has released the connection, also when that close raised.
        """
        release = threading.Event()
        try:
            with self._changed:
                if self._closing is None:
                    # One assignment both marks the connection closing and names this call
                    # its closer, so an interrupt can't leave one without the other.
                    self._closing = release
                    self._stopped = True
                    self._changed.notify_all()
                closing = self._closing
            if closing is not release:
                closing.wait()
                return
            # A call, not a nested ``try``: CPython leaves a nested ``try`` line outside the
            # outer one's handler, so an exception a tracer raises there would skip it.
            self._release(code, reason)
        finally:
            if self._closing is release:
                release.set()

    def _release(self, code: int, reason: str) -> None:
        """Send the close frame, leave the session and close the response, each attempted."""
        try:
            self._session.close(code, reason)
        finally:
            try:
                self._session.__exit__(None, None, None)
            finally:
                self._response.close()


class AsyncConnection:
    """An open WebSocket on an ``AsyncClient``; any task on its loop may ``stop`` or close it.

    httpx2's session runs a task group that must be entered and left in one task, so a
    task of the connection's own holds the session open and pumps its messages, one ahead
    of the waits.
    """

    def __init__(
        self, stream: _AsyncStream, response: httpx2.Response, write_timeout: float | None
    ) -> None:
        """Hold a session on ``stream``, the 101 ``response``'s, open in a task that pumps it.

        Each write to ``stream`` that takes longer than ``write_timeout`` seconds fails;
        ``None`` lets it wait for as long as the peer takes.
        """
        self._reads = _AsyncReads(stream, write_timeout)
        self._response = response
        # httpx2 types the stream as httpcore2's class; the wrapper only has its methods.
        self._session = AsyncWebSocketSession(
            cast("Any", self._reads),
            response=response,
            max_message_size_bytes=MAX_MESSAGE_BYTES,
            keepalive_ping_interval_seconds=None,
        )
        self._inbox: asyncio.Queue[_Item] = asyncio.Queue(maxsize=1)
        self._stopped = asyncio.Event()
        self._failure: Exception | None = None
        # A failed send's error, raised once the message the holder handed on is taken.
        self._lost: WebSocketNetworkError | None = None
        # Set by the first close to its own release signal, as on ``SyncConnection``.
        self._closing: asyncio.Event | None = None
        self._holding = False
        self._holder = asyncio.get_running_loop().create_task(self._hold())

    async def _hold(self) -> None:
        try:
            async with self._session:
                try:
                    while True:
                        await self._inbox.put(await self._next())
                except HTTPXWSException as exc:
                    await self._inbox.put(exc)
                    # Leaving the session closes it, and ``close`` cancels this task: the
                    # session stays open until then, so ``close`` sends its own close frame.
                    await self._stopped.wait()
        except Exception as exc:
            await self._inbox.put(exc)

    async def _next(self) -> str:
        self._holding = True
        try:
            return await self._session.receive_text()
        finally:
            self._holding = False
            self._reads.holder_moved()

    def _quiet(self) -> bool:
        return self._reads.reading and self._holding

    def _ready(self) -> Received | None:
        if self._stopped.is_set():
            return Quiet.STOPPED
        if self._failure is not None:
            raise self._failure
        if self._inbox.empty():
            return None if self._lost is None else self._accept(self._lost)
        return self._accept(self._inbox.get_nowait())

    def _accept(self, item: _Item) -> str:
        if isinstance(item, Exception):
            self._failure = item
        return _take(item)

    async def _settle(self) -> Received | None:
        # Each loop pass runs every task made ready before it, the holder handed a message
        # included, so a pass in which nothing moved while the session read and the holder
        # waited on it means nothing is on its way.
        last = -1
        while True:
            ready = self._ready()
            if ready is not None or (self._quiet() and self._reads.changes == last):
                return ready
            last = self._reads.changes
            await asyncio.sleep(0)

    async def _wait(self, seconds: float, clock: Clock) -> Received:
        ready = await self._settle()
        if ready is not None:
            return ready
        getter = asyncio.ensure_future(self._inbox.get())
        stopper = asyncio.ensure_future(self._stopped.wait())
        timer = asyncio.ensure_future(clock.asleep(seconds))
        waits: set[asyncio.Task[object]] = {getter, stopper, timer}
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pending in waits:
                pending.cancel()
        if self._stopped.is_set():
            return Quiet.STOPPED
        if getter.done() and not getter.cancelled():
            return self._accept(getter.result())
        return Quiet.SILENT

    async def receive(self, seconds: float, clock: Clock) -> Received:
        """Wait for the next message, at most ``seconds`` on ``clock`` once the wire is quiet.

        Raises:
            WebSocketDisconnect: The server closed the connection, or httpx2 did for a
                message over ``MAX_MESSAGE_BYTES``.
            WebSocketNetworkError: The transport failed.
            WebSocketInvalidTypeReceived: The server sent a frame that isn't text.
        """
        return await self._wait(seconds, clock)

    async def send(self, message: str) -> None:
        """Send ``message`` as one text frame.

        Raises:
            WebSocketNetworkError: The write failed, so httpx2 closed the session; every
                later wait raises it too.
            LocalProtocolError: wsproto's, which httpx2 raises unwrapped when the session
                had already closed.
        """
        try:
            await self._session.send_text(message)
        except WebSocketNetworkError as exc:
            # httpx2's reader reports the end only if its read had begun before the close.
            self._lost = exc
            raise

    @property
    def stopped(self) -> bool:
        """Whether ``stop`` or ``close`` has run: every wait now gives ``Quiet.STOPPED``."""
        return self._stopped.is_set()

    def stop(self) -> None:
        """End a pending wait, and every later one, with ``Quiet.STOPPED``; on the loop's thread."""
        self._stopped.set()

    async def close(self, code: int, reason: str) -> None:
        """Stop, send a close frame with ``code`` and ``reason``, and release the connection.

        Closing again sends nothing: a close from another task returns once the earlier
        close has released the connection, also when that close raised.
        """
        release = asyncio.Event()
        try:
            if self._closing is None:
                self._closing = release
                self._stopped.set()
            closing = self._closing
            if closing is not release:
                await closing.wait()
                return
            await self._release(code, reason)
        finally:
            if self._closing is release:
                release.set()

    async def _release(self, code: int, reason: str) -> None:
        """Send the close frame, end the holder task and close the response, each attempted."""
        try:
            await self._session.close(code, reason)
        finally:
            self._holder.cancel()
            try:
                # Waits without raising the holder's end, so the caller's own cancellation
                # still propagates from here.
                await asyncio.wait({self._holder})
            finally:
                await self._response.aclose()


Connection: TypeAlias = SyncConnection | AsyncConnection


def _network_stream(response: httpx2.Response, request: httpx2.Request) -> object:
    stream = response.extensions.get("network_stream")
    if stream is None:
        msg = "the 101 answer has no network stream to carry the WebSocket"
        raise httpx2.ProtocolError(msg, request=request)
    return stream


def open_sync(
    http: httpx2.Client, request: httpx2.Request, subprotocols: Sequence[str]
) -> SyncConnection | httpx2.Response:
    """Open a WebSocket for ``Client``: see the module for the answer.

    Its caller takes the connection it returns; nothing records it here. An interrupt or a
    failure before it returns closes the 101 answer, best effort: one landing after the
    connection is built, before it is returned, closes the answer but leaves the connection
    to nothing, and so does one inside the connection's construction once httpx2's session
    has started.

    Raises:
        httpx2.ProtocolError: The 101 answer carries no network stream.
    """
    request.headers.update(handshake_headers(subprotocols))
    response = http.send(request, stream=True, follow_redirects=False)
    if response.status_code != SWITCHING_PROTOCOLS:
        try:
            response.read()
        finally:
            response.close()
        return response
    try:
        stream = _network_stream(response, request)
        write_timeout = cast("float | None", request.extensions["timeout"]["write"])
        return SyncConnection(cast("_SyncStream", stream), response, write_timeout)
    except BaseException:
        response.close()
        raise


async def open_async(
    http: httpx2.AsyncClient, request: httpx2.Request, subprotocols: Sequence[str]
) -> AsyncConnection | httpx2.Response:
    """Open a WebSocket for ``AsyncClient``: see the module for the answer.

    Its caller takes the connection it returns, and an interrupt or a failure before it
    returns closes the 101 answer, best effort, as ``open_sync`` does.

    Raises:
        httpx2.ProtocolError: The 101 answer carries no network stream.
    """
    request.headers.update(handshake_headers(subprotocols))
    response = await http.send(request, stream=True, follow_redirects=False)
    if response.status_code != SWITCHING_PROTOCOLS:
        try:
            await response.aread()
        finally:
            await response.aclose()
        return response
    try:
        stream = _network_stream(response, request)
        write_timeout = cast("float | None", request.extensions["timeout"]["write"])
        return AsyncConnection(cast("_AsyncStream", stream), response, write_timeout)
    except BaseException:
        await response.aclose()
        raise
