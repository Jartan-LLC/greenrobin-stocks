"""Stopping a stream, on both clients.

A stop closes the connection with 1000; the iteration then ends with no exception and no
further update, a buffered one included, and stopping again does nothing.
"""

import asyncio
import threading
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncQuoteStream, StockQuoteUpdate
from greenrobin_stocks._streaming import protocol
from tests.streaming import messages
from tests.streaming.conftest import LIMIT, Subscriber

pytestmark = pytest.mark.unit


def opened(subscriber: Subscriber, *after: str) -> None:
    subscriber.prepare()
    subscriber.stream.text(*after)
    subscriber.subscribe()


def test_a_stop_between_updates_closes_and_ends_the_iteration_without_raising(
    subscriber: Subscriber,
):
    # GIVEN a batch of two, one of them already read, and another message behind it
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1), messages.quote("MSFT", bidPrice=2)),
        messages.feed_data(messages.quote("AAPL", bidPrice=3)),
    )
    (first,) = subscriber.take(1)

    subscriber.close()

    assert first.bid_price == Decimal(1)
    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.drain() == []
    assert subscriber.next_update() is None


def test_stopping_again_does_nothing(subscriber: Subscriber):
    opened(subscriber)
    subscriber.close()
    sent = list(subscriber.stream.sent)

    subscriber.close()

    assert subscriber.stream.sent == sent
    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.next_update() is None


def test_leaving_the_with_block_closes_the_stream(subscriber: Subscriber):
    opened(subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    quotes = subscriber.quotes
    assert quotes is not None

    if isinstance(quotes, AsyncQuoteStream):

        async def consume() -> object:
            async with quotes as entered:
                assert entered is quotes
                return await anext(quotes)

        update = subscriber.run(consume())
    else:
        with quotes as entered:
            assert entered is quotes
            update = next(quotes)

    assert getattr(update, "symbol", None) == "AAPL"
    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.next_update() is None


# A stop from another thread or task ends a pending wait at once


def test_a_stop_from_another_thread_ends_the_clients_wait_at_once(sync_subscriber: Subscriber):
    # GIVEN a Client caller waiting for the next update on a clock that never ends a wait
    opened(sync_subscriber)
    clock = sync_subscriber.hold()
    quotes = sync_subscriber.sync_quotes()
    started = clock.now()
    rendezvous: list[bool] = []

    def stop_once_waiting() -> None:
        # Stops even when the wait never began, so the case fails instead of hanging.
        rendezvous.append(clock.entered.wait(LIMIT))
        quotes.close()

    stopper = threading.Thread(target=stop_once_waiting)
    stopper.start()

    # WHEN another thread stops the stream while this one waits
    update = next(quotes, None)
    stopper.join(LIMIT)

    # THEN the wait ended with no update, no message and no clock advance; it is closed
    assert not stopper.is_alive()
    assert rendezvous == [True]
    assert update is None
    assert clock.now() == started
    assert sync_subscriber.stream.client_close == (1000, "")


def test_a_stop_from_another_task_ends_the_async_wait_at_once(async_subscriber: Subscriber):
    opened(async_subscriber)
    clock = async_subscriber.hold()
    quotes = async_subscriber.async_quotes()
    started = clock.now()

    async def stop_once_waiting() -> None:
        await clock.waiting()
        await quotes.aclose()

    async def caller() -> list[StockQuoteUpdate]:
        stopper = asyncio.ensure_future(stop_once_waiting())
        updates = [update async for update in quotes]
        await stopper
        return updates

    assert async_subscriber.run(caller()) == []
    assert clock.now() == started
    assert async_subscriber.stream.client_close == (1000, "")


def test_a_stop_from_another_thread_after_a_message_was_read_gives_no_update(
    sync_subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client stream with an update waiting
    opened(sync_subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    quotes = sync_subscriber.sync_quotes()
    read = protocol.quote_updates

    def read_then_stopped(*args: typing.Any) -> list[StockQuoteUpdate]:
        updates = read(*args)
        closer = threading.Thread(target=quotes.close)
        closer.start()
        closer.join(LIMIT)
        return updates

    # WHEN another thread closes the stream once the step has read the message
    monkeypatch.setattr(protocol, "quote_updates", read_then_stopped)
    update = next(quotes, None)

    # THEN the waiting caller gets no update, and the iteration is over
    assert update is None
    assert sync_subscriber.stream.client_close == (1000, "")
    assert next(quotes, None) is None


def test_cancelling_the_awaiting_task_closes_and_propagates(async_subscriber: Subscriber):
    opened(async_subscriber)
    clock = async_subscriber.hold()
    quotes = async_subscriber.async_quotes()

    async def cancel_while_waiting() -> None:
        waiter = asyncio.ensure_future(anext(quotes))
        await clock.waiting()
        waiter.cancel()
        await waiter

    with pytest.raises(asyncio.CancelledError):
        async_subscriber.run(cancel_while_waiting())

    assert async_subscriber.stream.client_close == (1000, "")
    assert async_subscriber.next_update() is None


def test_an_interrupt_between_effects_closes_the_clients_connection(
    sync_subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client stream with an update waiting, and its connection's pump thread
    before = set(threading.enumerate())
    opened(sync_subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    (pump,) = [
        thread
        for thread in threading.enumerate()
        if thread not in before and thread.name == "greenrobin-stocks-pump"
    ]

    def interrupted(*_: object) -> list[StockQuoteUpdate]:
        raise KeyboardInterrupt

    # WHEN Ctrl-C lands in the stream's own code, as it reads the update's message
    monkeypatch.setattr(protocol, "quote_updates", interrupted)
    with pytest.raises(KeyboardInterrupt):
        sync_subscriber.next_update()
    pump.join(LIMIT)

    # THEN the connection is closed, its pump thread has ended, and the iteration is over
    assert sync_subscriber.stream.client_close == (1000, "")
    assert not pump.is_alive()
    assert sync_subscriber.next_update() is None


def test_an_interrupt_between_effects_during_the_opening_closes_the_clients_connection(
    sync_subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client opening, its handshake's replies scripted
    before = set(threading.enumerate())
    sync_subscriber.prepare()
    pumps: list[threading.Thread] = []

    def interrupted(*_: object) -> protocol.Kind:
        pumps.extend(
            thread
            for thread in threading.enumerate()
            if thread not in before and thread.name == "greenrobin-stocks-pump"
        )
        raise KeyboardInterrupt

    # WHEN Ctrl-C lands in the opening's own code, as it reads the first reply
    monkeypatch.setattr(protocol, "kind_of", interrupted)
    with pytest.raises(KeyboardInterrupt):
        sync_subscriber.subscribe()
    (pump,) = pumps
    pump.join(LIMIT)

    # THEN the connection is closed and its pump thread has ended, with no stream returned
    assert sync_subscriber.stream.client_close == (1000, "")
    assert not pump.is_alive()
    assert sync_subscriber.quotes is None


# The caller's own exception, or leaving the block, closes the stream


def test_an_exception_inside_the_block_closes_and_the_callers_exception_is_seen(
    subscriber: Subscriber,
):
    opened(subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))

    class CallersError(Exception):
        pass

    def consume() -> None:
        if subscriber.kind == "AsyncClient":
            async_quotes = subscriber.async_quotes()

            async def consume_async() -> None:
                async with async_quotes:
                    async for _ in async_quotes:
                        raise CallersError

            subscriber.run(consume_async())
            return
        sync_quotes = subscriber.sync_quotes()
        with sync_quotes:
            for _ in sync_quotes:
                raise CallersError

    with pytest.raises(CallersError):
        consume()

    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.next_update() is None


def test_a_break_inside_the_block_closes_the_stream(subscriber: Subscriber):
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1), messages.quote("MSFT", bidPrice=2)),
    )
    quotes = subscriber.quotes
    assert quotes is not None
    seen: list[str | None] = []

    if isinstance(quotes, AsyncQuoteStream):

        async def consume() -> None:
            async with quotes:
                async for update in quotes:
                    seen.append(update.symbol)
                    break

        subscriber.run(consume())
    else:
        with quotes:
            for update in quotes:
                seen.append(update.symbol)
                break

    assert seen == ["AAPL"]
    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.next_update() is None


def test_a_bare_loop_left_early_leaves_the_stream_open_until_close(subscriber: Subscriber):
    # No finalizer; the docstring says to close or use with
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1), messages.quote("MSFT", bidPrice=2)),
    )
    (first,) = subscriber.take(1)

    assert first.symbol == "AAPL"
    assert subscriber.stream.client_close is None
    (second,) = subscriber.take(1)
    assert second.symbol == "MSFT"
