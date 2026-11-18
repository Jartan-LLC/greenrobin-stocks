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

from greenrobin_stocks._core import (
    ClientState,
    Quiet,
    Routine,
    close_connection,
    receive_message,
    run_async,
    run_sync,
)
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from greenrobin_stocks._streaming.opening import Subscription, closing
from greenrobin_stocks._streaming.protocol import Kind

# Each wait's bound, on the client's clock: the silent-stream bound, 2.5 x H.
_WAIT = 2.5 * protocol.KEEPALIVE_TIMEOUT


def next_updates(subscription: Subscription) -> Routine[list[StockQuoteUpdate] | None]:
    """Wait for the next ``FEED_DATA`` holding updates for the subscription's symbols.

    Returns:
        Its updates, in order; ``None`` once the connection is stopped or closed.

    Raises:
        UnreadableFieldError: An update's field can't be read; the connection is closed.
    """
    symbols = frozenset(subscription.symbols)
    while True:
        received = yield from receive_message(subscription.connection, _WAIT)
        if received is Quiet.STOPPED:
            return None
        if isinstance(received, Quiet):
            continue
        message = protocol.read_message(received)
        if message is not None and protocol.kind_of(message) is Kind.DATA:
            updates = protocol.quote_updates(message, symbols)
            if updates:
                return updates


class _Feed:
    """What both streams hold: the state, the subscription, the buffer and whether closed."""

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        self.state = state
        self.subscription = subscription
        self.buffer: collections.deque[StockQuoteUpdate] = collections.deque()
        self.closed = False

    def stop(self) -> bool:
        """Mark the stream closed and end a pending wait; ``False`` if it was closed already."""
        if self.closed:
            return False
        self.closed = True
        self.subscription.connection.stop()
        return True

    def step(self) -> Routine[list[StockQuoteUpdate] | None]:
        connection = self.subscription.connection
        return closing(connection, next_updates(self.subscription))

    def take(self, updates: list[StockQuoteUpdate] | None) -> StockQuoteUpdate | None:
        """Buffer a step's updates and return the first; ``None`` when the stream has ended."""
        if updates is None:
            self.closed = True
            return None
        self.buffer.extend(updates)
        return self.buffer.popleft()


class QuoteStream(Iterator[StockQuoteUpdate]):
    """The quote updates of a subscription on ``Client``, one at a time, as they arrive.

    Returned by ``Client.stream_quotes``; not built directly. Iterating blocks the calling
    thread until the next update. Close it with ``close()``, or by leaving the ``with``
    block that holds it.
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
            raise
        update = feed.take(None if feed.closed else updates)
        if update is None:
            raise StopIteration
        return update

    def close(self) -> None:
        """Close the stream and its connection; from any thread. Closing again does nothing.

        A wait for the next update in another thread ends at once, with no update.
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
    by leaving the ``async with`` block that holds it.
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
        update = feed.take(None if feed.closed else updates)
        if update is None:
            raise StopAsyncIteration
        return update

    async def aclose(self) -> None:
        """Close the stream and its connection; from any task. Closing again does nothing.

        A wait for the next update in another task ends at once, with no update.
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
