"""The two quote streams, and the step routines they run through the client that opened them.

A stream holds its client's state, the open subscription and the updates left from the
last ``FEED_DATA`` batch. Each step (wait for the next updates, close) is a routine run by
the client's driver: ``QuoteStream`` blocks the calling thread, ``AsyncQuoteStream`` awaits
in the calling task.
"""

import collections
from collections.abc import AsyncIterator, Iterator
from types import TracebackType
from typing import Self

from httpx2.websockets import HTTPXWSException

from greenrobin_stocks._core import (
    ClientState,
    Quiet,
    Received,
    Routine,
    close_connection,
    receive_message,
    run_async,
    run_sync,
)
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.errors import QuoteStreamEndedError, QuoteStreamTimeoutError
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from greenrobin_stocks._streaming.opening import Subscription, closing, try_send
from greenrobin_stocks._streaming.protocol import Kind


class _Feed:
    """What both streams hold: the state, the subscription, the buffer and the two clocks.

    ``last_received`` and ``last_sent`` are read from the client's clock: when the last
    message of any kind arrived, and when the client last sent one.
    """

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        self.state = state
        self.subscription = subscription
        self.symbols = frozenset(subscription.symbols)
        self.buffer: collections.deque[StockQuoteUpdate] = collections.deque()
        self.closed = False
        self.last_received = self.last_sent = subscription.opened_at

    def stop(self) -> bool:
        """Mark the stream closed and end a pending wait; ``False`` if it was closed already."""
        if self.closed:
            return False
        self.closed = True
        self.subscription.connection.stop()
        return True

    def step(self) -> Routine[list[StockQuoteUpdate] | None]:
        """The next step: wait for updates, closing the connection if it raises."""
        return closing(self.subscription.connection, next_updates(self))

    def take(self, updates: list[StockQuoteUpdate] | None) -> StockQuoteUpdate | None:
        """Buffer a step's updates and return the first; ``None`` when the stream has ended."""
        # A close from another thread can land after the step read its message.
        if updates is None or self.closed:
            self.closed = True
            return None
        self.buffer.extend(updates)
        return self.buffer.popleft()


def _wait(feed: _Feed) -> Routine[Received]:
    """Wait for the next message until the first of the feed's two deadlines.

    Once the silent-stream bound has passed, the wait still takes a message that arrived
    while the caller was away between waits, so the bound counts only time in which
    nothing arrived.

    Returns:
        The message; ``Quiet.SILENT`` once a keepalive deadline passed, the ``KEEPALIVE``
        sent if it was due; ``Quiet.STOPPED`` once the connection is stopped or closed.

    Raises:
        QuoteStreamEndedError: Robinhood closed the connection or sent a frame that isn't
            text, or the connection was lost.
        QuoteStreamTimeoutError: The silent-stream bound passed with no message.
    """
    connection, clock = feed.subscription.connection, feed.state.clock
    now = clock.now()
    silent_due = feed.last_received + protocol.SILENT_SECONDS
    keepalive_due = feed.last_sent + protocol.KEEPALIVE_EVERY
    if keepalive_due <= now < silent_due:
        # A failed send means the connection ended; the next wait raises how.
        yield from try_send(connection, protocol.keepalive_message())
        feed.last_sent = now
        return Quiet.SILENT
    failure: HTTPXWSException
    try:
        received = yield from receive_message(
            connection, max(min(silent_due, keepalive_due) - now, 0.0)
        )
    except HTTPXWSException as exc:
        failure = exc
    else:
        if now >= silent_due and received is Quiet.SILENT:
            raise QuoteStreamTimeoutError(protocol.SILENT_SECONDS)
        return received
    # Raised after the handler: Robinhood's close reason stays out of the chain.
    end = protocol.failed_receive(failure, feed.subscription.tokens)
    if end is None:
        raise QuoteStreamEndedError("lost") from failure
    raise end


def next_updates(feed: _Feed) -> Routine[list[StockQuoteUpdate] | None]:
    """Wait for the next ``FEED_DATA`` holding updates for the subscribed symbols.

    Every message of any kind is a sign of life. One that ends the stream raises; data for
    no subscribed symbol, and every other kind, is passed over.

    Returns:
        Its updates, in order; ``None`` once the connection is stopped or closed.

    Raises:
        QuoteStreamEndedError: The stream ended without the caller stopping it.
        QuoteStreamTimeoutError: No message arrived for the silent-stream bound.
        UnreadableFieldError: An update's field can't be read.
    """
    while True:
        received = yield from _wait(feed)
        if received is Quiet.STOPPED:
            return None
        if isinstance(received, Quiet):
            continue
        feed.last_received = feed.state.clock.now()
        message = protocol.read_message(received)
        kind = protocol.kind_of(message)
        if kind is Kind.UNAUTHORIZED:
            raise QuoteStreamEndedError("session")
        end = protocol.ended_by(kind, message, feed.subscription.tokens)
        if end is not None:
            raise end
        if message is not None and kind is Kind.DATA:
            updates = protocol.quote_updates(message, feed.symbols)
            if updates:
                return updates


class QuoteStream(Iterator[StockQuoteUpdate]):
    """The quote updates of a subscription on ``Client``, one at a time, as they arrive.

    Returned by ``Client.stream_quotes``; not built directly. Iterating blocks the calling
    thread until the next update. Close it with ``close()``, or by leaving the ``with``
    block that holds it; the iteration then ends. Any other end raises from the iteration,
    as ``Client.stream_quotes`` says, after closing the connection; the iteration ends
    after that too.
    """

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        """Hold an open subscription of the client whose state is ``state``.

        Args:
            state: The state of the client that opened it.
            subscription: The open subscription.
        """
        self._feed = _Feed(state, subscription)

    def __next__(self) -> StockQuoteUpdate:
        """Return the next update, waiting for it.

        Raises:
            StopIteration: The stream is closed.
            QuoteStreamEndedError: The stream ended without the caller stopping it.
            QuoteStreamTimeoutError: No message arrived for the silent-stream bound.
            UnreadableFieldError: An update's field can't be read.
        """
        feed = self._feed
        if feed.closed:
            raise StopIteration
        if feed.buffer:
            return feed.buffer.popleft()
        try:
            updates = run_sync(feed.state, feed.step())
        except BaseException:
            feed.closed = True
            # An interrupt raised in the step's own code, between two effects, skips
            # ``closing``; closing an already closed connection does nothing.
            run_sync(feed.state, close_connection(feed.subscription.connection))
            raise
        update = feed.take(updates)
        if update is None:
            raise StopIteration
        return update

    def close(self) -> None:
        """Close the stream and its connection; from any thread. Closing again does nothing.

        A wait for the next update in another thread ends at once, with no update. A close
        from another thread returns at once, possibly before an earlier close has released
        the connection.
        """
        feed = self._feed
        if feed.stop():
            run_sync(feed.state, close_connection(feed.subscription.connection))

    def __enter__(self) -> Self:
        """Return the stream, to be closed when the ``with`` block exits."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the stream; an exception raised in the block propagates."""
        self.close()


class AsyncQuoteStream(AsyncIterator[StockQuoteUpdate]):
    """The quote updates of a subscription on ``AsyncClient``, one at a time, as they arrive.

    Returned by awaiting ``AsyncClient.stream_quotes``; not built directly. Each wait for
    the next update is awaited, so other tasks run meanwhile. Close it with ``aclose()``, or
    by leaving the ``async with`` block that holds it; the iteration then ends. Any other
    end raises from the iteration, as ``AsyncClient.stream_quotes`` says, after closing the
    connection; cancelling the awaiting task closes it too.
    """

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        """Hold an open subscription of the client whose state is ``state``.

        Args:
            state: The state of the client that opened it.
            subscription: The open subscription.
        """
        self._feed = _Feed(state, subscription)

    async def __anext__(self) -> StockQuoteUpdate:
        """Return the next update, awaiting it.

        Raises:
            StopAsyncIteration: The stream is closed.
            QuoteStreamEndedError: The stream ended without the caller stopping it.
            QuoteStreamTimeoutError: No message arrived for the silent-stream bound.
            UnreadableFieldError: An update's field can't be read.
        """
        feed = self._feed
        if feed.closed:
            raise StopAsyncIteration
        if feed.buffer:
            return feed.buffer.popleft()
        try:
            updates = await run_async(feed.state, feed.step())
        except BaseException:
            feed.closed = True
            raise
        update = feed.take(updates)
        if update is None:
            raise StopAsyncIteration
        return update

    async def aclose(self) -> None:
        """Close the stream and its connection; from any task. Closing again does nothing.

        A wait for the next update in another task ends at once, with no update. A close
        from another task returns at once, possibly before an earlier close has released
        the connection.
        """
        feed = self._feed
        if feed.stop():
            await run_async(feed.state, close_connection(feed.subscription.connection))

    async def __aenter__(self) -> Self:
        """Return the stream, to be closed when the ``async with`` block exits."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the stream; an exception raised in the block propagates."""
        await self.aclose()
