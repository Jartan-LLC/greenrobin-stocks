"""Long-lived WebSocket connections, which the connection effects open, use and close.

An opening sends the routine's request, a GET built on the client's httpx2 client, with the
WebSocket handshake headers added, so the request keeps its own headers and bound. On 101
the answer is a connection of the driver's kind; on any other status it is the response,
read and closed, for the routine to judge. httpx2's own ping keepalive is off: liveness is
the routine's bounded wait on the client's clock, and a periodic message is the routine's
send after a silent wait.

A connection hands its received text messages to waits one at a time, in order. A wait
ends with the next message; with ``Quiet.SILENT`` once its bound has passed on the client's
clock; with ``Quiet.STOPPED`` once the connection is stopped or closed; or by raising
httpx2's ``WebSocketDisconnect`` (the server closed it, with its code and reason) or
``WebSocketNetworkError`` (the transport failed), again on each later wait. ``stop`` may
come from another thread (``SyncConnection``) or task (``AsyncConnection``). A
``BaseException`` that isn't an ``Exception``, such as a cancellation, raised during a
wait closes the connection before it propagates. Nothing here logs.
"""

import asyncio
import base64
import collections
import enum
import secrets
import threading
from collections.abc import Sequence
from typing import TypeAlias

import httpx2
from httpx2.websockets import AsyncWebSocketSession, HTTPXWSException, WebSocketSession

from greenrobin_stocks._core.clock import Clock

SWITCHING_PROTOCOLS = 101
NORMAL_CLOSURE = 1000

# A sync wait's bound is slept in steps of at most this many seconds: a clock's sleep
# can't be interrupted, so a wait that a message or a stop ended frees its timer thread
# within one step rather than at the bound.
_TIMER_STEP = 1.0
# How long the sync pump waits on the session before checking that the connection is
# still open: before Python 3.13 httpx2's close doesn't wake a waiting receive.
_PUMP_POLL = 0.5


class Quiet(enum.Enum):
    """How a wait for the next message ended without one."""

    SILENT = enum.auto()
    """The bound passed on the client's clock."""
    STOPPED = enum.auto()
    """The connection was stopped or closed."""


Received: TypeAlias = str | Quiet
_Item: TypeAlias = str | HTTPXWSException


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


def _take(item: _Item) -> str:
    if isinstance(item, HTTPXWSException):
        raise item
    return item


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
    one ahead of the waits, so httpx2's queue keeps bounding what is held.
    """

    def __init__(self, session: WebSocketSession, response: httpx2.Response) -> None:
        """Start ``session``, the 101 ``response``'s, and pump its messages."""
        self._session = session
        self._response = response
        self._changed = threading.Condition()
        self._inbox: collections.deque[_Item] = collections.deque()
        self._failure: HTTPXWSException | None = None
        self._stopped = False
        self._closed = False
        session.__enter__()
        threading.Thread(target=self._pump, name="greenrobin-stocks-pump", daemon=True).start()

    def _pump(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._closed or not self._inbox)
                if self._closed:
                    return
            item: _Item
            try:
                item = self._session.receive_text(timeout=_PUMP_POLL)
            except TimeoutError:
                continue
            except HTTPXWSException as exc:
                item = exc
            with self._changed:
                self._inbox.append(item)
                self._changed.notify_all()
            if isinstance(item, HTTPXWSException):
                return

    def _ready(self) -> Received | None:
        if self._stopped:
            return Quiet.STOPPED
        if self._failure is not None:
            raise self._failure
        if not self._inbox:
            return None
        item = self._inbox.popleft()
        self._changed.notify_all()
        if isinstance(item, HTTPXWSException):
            self._failure = item
        return _take(item)

    def _wait(self, seconds: float, clock: Clock) -> Received:
        with self._changed:
            ready = self._ready()
            if ready is not None:
                return ready
            timer = _Timer(clock, seconds, self._changed)
            try:
                self._changed.wait_for(lambda: timer.fired or self._stopped or bool(self._inbox))
            finally:
                timer.cancel()
            ready = self._ready()
            return Quiet.SILENT if ready is None else ready

    def receive(self, seconds: float, clock: Clock) -> Received:
        """Wait for the next message, at most ``seconds`` on ``clock``.

        Raises:
            WebSocketDisconnect: The server closed the connection.
            WebSocketNetworkError: The transport failed.
        """
        try:
            return self._wait(seconds, clock)
        except Exception:
            raise
        except BaseException:
            self.close(NORMAL_CLOSURE, "")
            raise

    def send(self, message: str) -> None:
        """Send ``message`` as one text frame."""
        self._session.send_text(message)

    def stop(self) -> None:
        """End a pending wait, and every later one, with ``Quiet.STOPPED``, from any thread."""
        with self._changed:
            self._stopped = True
            self._changed.notify_all()

    def close(self, code: int, reason: str) -> None:
        """Stop, send a close frame with ``code`` and ``reason``, and release the connection.

        Closing again does nothing.
        """
        with self._changed:
            if self._closed:
                return
            self._closed = self._stopped = True
            self._changed.notify_all()
        try:
            self._session.close(code, reason)
            self._session.__exit__(None, None, None)
        finally:
            self._response.close()


class AsyncConnection:
    """An open WebSocket on an ``AsyncClient``; any task on its loop may ``stop`` or close it.

    httpx2's session runs a task group that must be entered and left in one task, so a
    task of the connection's own holds the session open and pumps its messages, one ahead
    of the waits.
    """

    def __init__(self, session: AsyncWebSocketSession, response: httpx2.Response) -> None:
        """Hold ``session``, the 101 ``response``'s, open in a task that pumps its messages."""
        self._session = session
        self._response = response
        self._inbox: asyncio.Queue[_Item] = asyncio.Queue(maxsize=1)
        self._stopped = asyncio.Event()
        self._failure: HTTPXWSException | None = None
        self._closed = False
        self._holder = asyncio.get_running_loop().create_task(self._hold())

    async def _hold(self) -> None:
        async with self._session:
            try:
                while True:
                    await self._inbox.put(await self._session.receive_text())
            except HTTPXWSException as exc:
                await self._inbox.put(exc)

    def _ready(self) -> Received | None:
        if self._stopped.is_set():
            return Quiet.STOPPED
        if self._failure is not None:
            raise self._failure
        if self._inbox.empty():
            return None
        return self._accept(self._inbox.get_nowait())

    def _accept(self, item: _Item) -> str:
        if isinstance(item, HTTPXWSException):
            self._failure = item
        return _take(item)

    async def _wait(self, seconds: float, clock: Clock) -> Received:
        ready = self._ready()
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
        """Wait for the next message, at most ``seconds`` on ``clock``, without blocking the loop.

        Raises:
            WebSocketDisconnect: The server closed the connection.
            WebSocketNetworkError: The transport failed.
        """
        try:
            return await self._wait(seconds, clock)
        except Exception:
            raise
        except BaseException:
            await self.close(NORMAL_CLOSURE, "")
            raise

    async def send(self, message: str) -> None:
        """Send ``message`` as one text frame."""
        await self._session.send_text(message)

    def stop(self) -> None:
        """End a pending wait, and every later one, with ``Quiet.STOPPED``; on the loop's thread."""
        self._stopped.set()

    async def close(self, code: int, reason: str) -> None:
        """Stop, send a close frame with ``code`` and ``reason``, and release the connection.

        Closing again does nothing.
        """
        if self._closed:
            return
        self._closed = True
        self._stopped.set()
        try:
            await self._session.close(code, reason)
            self._holder.cancel()
            # Waits without raising the holder's end, so the caller's own cancellation
            # still propagates from here.
            await asyncio.wait({self._holder})
        finally:
            await self._response.aclose()


Connection: TypeAlias = SyncConnection | AsyncConnection


def open_sync(
    http: httpx2.Client, request: httpx2.Request, subprotocols: Sequence[str]
) -> SyncConnection | httpx2.Response:
    """Open a WebSocket for ``Client``: see the module for the answer."""
    request.headers.update(handshake_headers(subprotocols))
    response = http.send(request, stream=True)
    if response.status_code != SWITCHING_PROTOCOLS:
        try:
            response.read()
        finally:
            response.close()
        return response
    session = WebSocketSession(
        response.extensions["network_stream"],
        response=response,
        keepalive_ping_interval_seconds=None,
    )
    return SyncConnection(session, response)


async def open_async(
    http: httpx2.AsyncClient, request: httpx2.Request, subprotocols: Sequence[str]
) -> AsyncConnection | httpx2.Response:
    """Open a WebSocket for ``AsyncClient``: see the module for the answer."""
    request.headers.update(handshake_headers(subprotocols))
    response = await http.send(request, stream=True)
    if response.status_code != SWITCHING_PROTOCOLS:
        try:
            await response.aread()
        finally:
            await response.aclose()
        return response
    session = AsyncWebSocketSession(
        response.extensions["network_stream"],
        response=response,
        keepalive_ping_interval_seconds=None,
    )
    return AsyncConnection(session, response)
