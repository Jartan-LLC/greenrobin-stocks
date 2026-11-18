"""Stopping a stream, on both clients (SD-7, ST-001 AC-002-1 groundwork and ST-002 AC-002-1).

A stop closes the connection with 1000; the iteration then ends with no exception and no
further update, a buffered one included, and stopping again does nothing.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncQuoteStream
from tests.streaming import messages
from tests.streaming.conftest import Subscriber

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
