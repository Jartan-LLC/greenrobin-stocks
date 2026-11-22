"""The both-clients fixture: one case text subscribes on ``Client`` and ``AsyncClient``.

``subscriber`` runs each case twice, as ``[Client]`` and ``[AsyncClient]``, on a client
``build_client`` builds on the suite mock (``http``), with a ``FakeClock`` and a
``ScriptedStream``. Its adapter gives the case one text for both: ``subscribe`` calls
``stream_quotes`` and keeps the stream, ``next_update``, ``take``, ``drain`` and ``close``
read and close it, the ``AsyncClient`` side through this fixture's own ``asyncio.Runner``
(the harness keeps its runner private, so it can't drive an async stream). ``prepare``
registers the lookup's and the token read's answers and scripts the server's handshake.

``HeldClock`` holds every wait until the case releases it, so a wait ends only by a
message, a stop or a cancellation: the concurrency cases use it. No harness or
``tests/conftest.py`` edit.
"""

import asyncio
import threading
from collections.abc import Coroutine, Iterator
from dataclasses import dataclass, field
from typing import Any, TypeVar, cast

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, AsyncQuoteStream, Client, QuoteStream, StockQuoteUpdate
from greenrobin_stocks._core import ClientState, set_clock
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from tests.conftest import HttpMock
from tests.harness import CLIENT_KINDS, FakeClock, ScriptedStream, build_client
from tests.streaming import messages

_T = TypeVar("_T")

# A failing case's own limit on a held wait, in real seconds, never reached when it passes.
LIMIT = 10.0


class HeldClock(FakeClock):
    """A fake clock whose waits don't end until ``release``; ``entered`` marks each start.

    A released wait returns without moving the clock.
    """

    def __init__(self, now: float) -> None:
        super().__init__(now)
        self.entered = threading.Event()
        self._released = threading.Event()
        self._aentered: asyncio.Event | None = None
        self._areleased: asyncio.Event | None = None

    def _async_events(self) -> tuple[asyncio.Event, asyncio.Event]:
        # Made on first use, in the event loop that uses them.
        if self._aentered is None or self._areleased is None:
            self._aentered, self._areleased = asyncio.Event(), asyncio.Event()
            if self._released.is_set():
                self._areleased.set()
        return self._aentered, self._areleased

    def sleep(self, seconds: float) -> None:
        self.entered.set()
        if not self._released.wait(LIMIT):
            raise AssertionError("a held wait was never released")

    async def asleep(self, seconds: float) -> None:
        self.entered.set()
        entered, released = self._async_events()
        entered.set()
        await asyncio.wait_for(released.wait(), LIMIT)

    async def waiting(self) -> None:
        """Return once an awaited wait has begun, on this event loop."""
        entered, _ = self._async_events()
        await asyncio.wait_for(entered.wait(), LIMIT)

    def release(self) -> None:
        """Let every wait, current and later, return."""
        self._released.set()
        if self._areleased is not None:
            self._areleased.set()


class HeartbeatClock(FakeClock):
    """A fake clock on which the server sends scripted messages at scripted times.

    A wait whose bound would pass a message's time moves the clock to that time, has the
    stream send the message, and is then held, so only the message ends it; the next wait
    to start, or ``release``, lets it return without moving the clock. Every other wait
    returns at once, moving the clock by its bound, as ``FakeClock``'s do.
    """

    def __init__(
        self, stream: ScriptedStream, schedule: list[tuple[float, str]], now: float
    ) -> None:
        """Start at ``now``; send each ``(seconds after now, message)`` of ``schedule``."""
        super().__init__(now)
        self._stream = stream
        self._schedule = [(self.now() + offset, message) for offset, message in schedule]
        self._holds: list[threading.Event] = []

    def _due(self, seconds: float) -> str | None:
        for held in self._holds:
            held.set()
        if not self._schedule or self._schedule[0][0] > self.now() + max(seconds, 0.0):
            return None
        at, message = self._schedule.pop(0)
        self._advance(at - self.now())
        return message

    def sleep(self, seconds: float) -> None:
        message = self._due(seconds)
        if message is None:
            self._advance(seconds)
            return
        held = threading.Event()
        self._holds.append(held)
        self._stream.text(message)
        if not held.wait(LIMIT):
            raise AssertionError("a held wait was never released")

    async def asleep(self, seconds: float) -> None:
        message = self._due(seconds)
        if message is None:
            self._advance(seconds)
            return
        self._stream.text(message)
        # Held until the message ends the wait, which cancels this sleep.
        await asyncio.sleep(LIMIT)
        raise AssertionError("a held wait was never released")

    def release(self) -> None:
        """Let every held wait return."""
        for held in self._holds:
            held.set()


@dataclass
class Subscriber:
    """One run's client, its mock, clock and stream, and the subscription a case opened."""

    kind: str
    http: HttpMock
    clock: FakeClock
    stream: ScriptedStream
    client: Client | AsyncClient
    runner: asyncio.Runner
    quotes: QuoteStream | AsyncQuoteStream | None = None
    held: list[HeldClock | HeartbeatClock] = field(default_factory=list[HeldClock | HeartbeatClock])

    @property
    def state(self) -> ClientState:
        """The client's state."""
        return self.client._state

    def run(self, coroutine: Coroutine[Any, Any, _T]) -> _T:
        """Run ``coroutine`` to completion on this run's event loop."""
        return self.runner.run(coroutine)

    def hold(self) -> HeldClock:
        """Give the client a ``HeldClock`` from now on, released when the case ends."""
        clock = HeldClock(self.clock.now())
        self.held.append(clock)
        set_clock(self.state, clock)
        self.clock = clock
        return clock

    def beat(self, *schedule: tuple[float, str]) -> HeartbeatClock:
        """Give the client a ``HeartbeatClock`` sending ``schedule`` from now on."""
        clock = HeartbeatClock(self.stream, list(schedule), self.clock.now())
        self.held.append(clock)
        set_clock(self.state, clock)
        self.clock = clock
        return clock

    def prepare(
        self, symbols: tuple[str, ...] = messages.SYMBOLS, *, unknown: tuple[str, ...] = ()
    ) -> None:
        """Register the lookup and the token read for ``symbols``, and script the handshake.

        The lookup is one quotes request per ``QUOTES_BATCH`` symbols, as the quotes read sends.
        """
        for start in range(0, len(symbols), QUOTES_BATCH):
            batch = symbols[start : start + QUOTES_BATCH]
            self.http.get(
                messages.QUOTES_URL,
                query={"symbols": ",".join(batch)},
                json=messages.quotes_answer(batch, unknown),
            )
        self.http.get(messages.TOKEN_URL, json=messages.token_answer())
        self.stream.text(*messages.HANDSHAKE)

    def subscribe(self, input_symbols: object = messages.SYMBOLS) -> None:
        """Call ``stream_quotes`` and keep the stream it returns."""
        if isinstance(self.client, AsyncClient):
            self.quotes = self.run(self.client.stream_quotes(cast("Any", input_symbols)))
        else:
            self.quotes = self.client.stream_quotes(cast("Any", input_symbols))

    def sync_quotes(self) -> QuoteStream:
        """The ``Client`` run's stream."""
        assert isinstance(self.quotes, QuoteStream)
        return self.quotes

    def async_quotes(self) -> AsyncQuoteStream:
        """The ``AsyncClient`` run's stream."""
        assert isinstance(self.quotes, AsyncQuoteStream)
        return self.quotes

    def next_update(self) -> StockQuoteUpdate | None:
        """The stream's next update, waiting for it; ``None`` once the iteration ends."""
        quotes = self.quotes
        assert quotes is not None
        if isinstance(quotes, AsyncQuoteStream):
            try:
                return self.run(anext(quotes))
            except StopAsyncIteration:
                return None
        return next(quotes, None)

    def take(self, count: int) -> list[StockQuoteUpdate]:
        """The next ``count`` updates; fails if the iteration ends first."""
        updates: list[StockQuoteUpdate] = []
        for _ in range(count):
            update = self.next_update()
            assert update is not None, f"the stream ended after {len(updates)} updates"
            updates.append(update)
        return updates

    def drain(self) -> list[StockQuoteUpdate]:
        """Every update until the iteration ends, as ``for`` and ``async for`` read them."""
        quotes = self.quotes
        assert quotes is not None
        if isinstance(quotes, AsyncQuoteStream):

            async def read() -> list[StockQuoteUpdate]:
                return [update async for update in quotes]

            return self.run(read())
        return list(quotes)

    def close(self) -> None:
        """Close the stream: ``close()`` or ``aclose()``."""
        quotes = self.quotes
        assert quotes is not None
        if isinstance(quotes, AsyncQuoteStream):
            self.run(quotes.aclose())
        else:
            quotes.close()

    def finish(self) -> None:
        """Release held clocks, close the stream and the httpx2 client, end the loop."""
        for clock in self.held:
            clock.release()
        try:
            if self.quotes is not None:
                self.close()
        finally:
            http = self.state.http
            if isinstance(http, httpx2.AsyncClient):
                self.run(http.aclose())
            else:
                http.close()
            self.runner.close()


def new_subscriber(kind: str, http: HttpMock) -> Subscriber:
    """A subscriber of ``kind``, on the suite mock, logged in, with a new clock and stream."""
    clock, stream = FakeClock(), ScriptedStream()
    runner = asyncio.Runner()
    cls: type[Client] | type[AsyncClient] = Client if kind == "Client" else AsyncClient
    client = build_client(cls, handler=http.handle, clock=clock, stream=stream)
    return Subscriber(kind, http, clock, stream, client, runner)


@pytest.fixture(params=CLIENT_KINDS)
def subscriber(request: pytest.FixtureRequest, http: HttpMock) -> Iterator[Subscriber]:
    """A ``Subscriber`` on a ``Client``, then on an ``AsyncClient``."""
    run = new_subscriber(cast("str", request.param), http)
    try:
        yield run
    finally:
        run.finish()


@pytest.fixture
def sync_subscriber(http: HttpMock) -> Iterator[Subscriber]:
    """A ``Subscriber`` on a ``Client`` only, for the cases an AC names for it."""
    run = new_subscriber("Client", http)
    try:
        yield run
    finally:
        run.finish()


@pytest.fixture
def async_subscriber(http: HttpMock) -> Iterator[Subscriber]:
    """A ``Subscriber`` on an ``AsyncClient`` only, for the cases an AC names for it."""
    run = new_subscriber("AsyncClient", http)
    try:
        yield run
    finally:
        run.finish()
