"""The two quote streams, and the step routines they run through the client that opened them.

A stream holds its client's state, the open subscription and the updates left from the
last ``FEED_DATA`` batch. Each step (wait for the next updates, close) is run by the
subscription's owner through the client's driver: ``QuoteStream`` blocks the calling
thread, ``AsyncQuoteStream`` awaits in the calling task. A stream is closed once its
connection is stopped, which every end does: its own close, a failed step, or its client
closing the connection.
"""

import collections
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Self

from httpx2.websockets import HTTPXWSException

from greenrobin_stocks._core import ClientState, Quiet, Received, Routine, receive_message
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.errors import QuoteStreamEndedError, QuoteStreamTimeoutError
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from greenrobin_stocks._streaming.opening import Subscription
from greenrobin_stocks._streaming.owner import try_send
from greenrobin_stocks._streaming.protocol import Kind


@dataclass
class _Feed:
    """What both streams hold: the state, the subscription, the buffer and the two clocks.

    ``symbols`` maps each subscribed symbol, as the stream spells it, to the caller's.
    ``last_received`` and ``last_sent`` are read from the client's clock: when the last
    message of any kind arrived, and when the client last sent one.
    """

    state: ClientState
    subscription: Subscription
    symbols: Mapping[str, str]
    buffer: collections.deque[StockQuoteUpdate]
    last_received: float
    last_sent: float


def _new_feed(state: ClientState, subscription: Subscription) -> _Feed:
    """A stream's feed, just opened: no update buffered, both clocks at the opening."""
    opened_at = subscription.opened_at
    return _Feed(
        state,
        subscription,
        protocol.subscribed_symbols(subscription.symbols),
        collections.deque(),
        opened_at,
        opened_at,
    )


def _wait(feed: _Feed) -> Routine[Received]:
    """Wait for the next message until the first of the feed's two deadlines.

    Once the silent-stream bound has passed, the wait still takes a message that arrived
    while the caller was away between waits, so the bound counts only time in which
    nothing arrived.

    Returns:
        The message; ``Quiet.SILENT`` once a keepalive deadline passed, the ``KEEPALIVE``
        sent if it was due; ``Quiet.STOPPED`` once the connection is stopped or closed.

    Raises:
        QuoteStreamEndedError: Robinhood closed the connection, sent a frame that isn't
            text or a message over the bound, or the connection was lost.
        QuoteStreamTimeoutError: The silent-stream bound passed with no message.
    """
    connection, clock = feed.subscription.owner.connection, feed.state.clock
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
        kind, message = protocol.classify(received, feed.subscription.tokens)
        if kind is Kind.UNAUTHORIZED:
            raise QuoteStreamEndedError("session")
        if kind is Kind.DATA:
            updates = protocol.quote_updates(message, feed.symbols)
            if updates:
                return updates


class QuoteStream(Iterator[StockQuoteUpdate]):
    """The quote updates of a subscription on ``Client``, one at a time, as they arrive.

    Returned by ``Client.stream_quotes``; not built directly. Iterating blocks the calling
    thread until the next update. Close it with ``close()``, or by leaving the ``with``
    block that holds it, or close its client; the iteration then ends. Any other end raises
    from the iteration, as ``Client.stream_quotes`` says, after closing the connection; the
    iteration ends after that too.
    """

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        """Hold the subscription ``Client.stream_quotes`` opened, with its client's state."""
        self._feed = _new_feed(state, subscription)

    def __next__(self) -> StockQuoteUpdate:
        """Return the next update, waiting for it.

        Raises:
            StopIteration: The stream is closed.
            QuoteStreamEndedError: The stream ended without the caller stopping it.
            QuoteStreamTimeoutError: No message arrived for the silent-stream bound.
            UnreadableFieldError: An update's field can't be read.
        """
        feed = self._feed
        owner = feed.subscription.owner
        if owner.closed:
            raise StopIteration
        if feed.buffer:
            return feed.buffer.popleft()
        updates = owner.run(next_updates(feed))
        # A close from another thread can land after the step read its message.
        if updates is None or owner.closed:
            raise StopIteration
        feed.buffer.extend(updates)
        return feed.buffer.popleft()

    def close(self) -> None:
        """Close the stream and its connection; from any thread. Closing again does nothing.

        A wait for the next update in another thread ends at once, with no update. A close
        from another thread returns once the earlier close has released the connection.
        Closing the stream's client closes it the same way.
        """
        self._feed.subscription.owner.close()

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
    by leaving the ``async with`` block that holds it, or close its client; the iteration
    then ends. Any other end raises from the iteration, as ``AsyncClient.stream_quotes``
    says, after closing the connection; cancelling the awaiting task closes it too.
    """

    def __init__(self, state: ClientState, subscription: Subscription) -> None:
        """Hold the subscription ``AsyncClient.stream_quotes`` opened, with its client's state."""
        self._feed = _new_feed(state, subscription)

    async def __anext__(self) -> StockQuoteUpdate:
        """Return the next update, awaiting it.

        Raises:
            StopAsyncIteration: The stream is closed.
            QuoteStreamEndedError: The stream ended without the caller stopping it.
            QuoteStreamTimeoutError: No message arrived for the silent-stream bound.
            UnreadableFieldError: An update's field can't be read.
        """
        feed = self._feed
        owner = feed.subscription.owner
        if owner.closed:
            raise StopAsyncIteration
        if feed.buffer:
            return feed.buffer.popleft()
        updates = await owner.arun(next_updates(feed))
        # A close from another task can land after the step read its message.
        if updates is None or owner.closed:
            raise StopAsyncIteration
        feed.buffer.extend(updates)
        return feed.buffer.popleft()

    async def aclose(self) -> None:
        """Close the stream and its connection; from any task. Closing again does nothing.

        A wait for the next update in another task ends at once, with no update. A close
        from another task returns once the earlier close has released the connection.
        Closing the stream's client closes it the same way.
        """
        await self._feed.subscription.owner.aclose()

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
