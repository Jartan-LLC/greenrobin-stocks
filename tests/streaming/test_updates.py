"""The updates a stream gives, on both clients.

Each case scripts the server's messages on the run's ``ScriptedStream`` and reads the
stream through this package's ``subscriber``, once on ``Client`` and once on ``AsyncClient``;
every expected value below is written out by hand.
"""

import asyncio
import datetime
import logging
import threading
import time
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks import StockQuote, StockQuoteUpdate, UnreadableFieldError
from greenrobin_stocks._models.base import declared_fields
from greenrobin_stocks._streaming.models import update_from_event
from tests.streaming import messages
from tests.streaming.conftest import LIMIT, Subscriber

pytestmark = pytest.mark.unit

UTC = datetime.UTC
# 0001-01-01T00:00:00 and 9999-12-31T23:59:59.999, in milliseconds since the epoch.
FIRST_MILLISECOND = -62_135_596_800_000
LAST_MILLISECOND = 253_402_300_799_999
EXACT = (
    '{"type": "FEED_DATA", "channel": 1, "data": [{"eventType": "Quote", "eventSymbol": "AAPL",'
    ' "bidPrice": 150.1250, "bidSize": 300.0, "bidTime": 1700000000123,'
    ' "askPrice": "150.1300", "askSize": 2, "askTime": 1.7000000002E12,'
    ' "bidExchangeCode": "Q"}]}'
)


def opened(subscriber: Subscriber, *after: str) -> None:
    """Prepare the opening, script ``after`` to follow it, and subscribe to ``SYMBOLS``."""
    subscriber.prepare()
    subscriber.stream.text(*after)
    subscriber.subscribe()


def summary(update: StockQuoteUpdate) -> tuple[object, ...]:
    return (update.symbol, update.bid_price, update.ask_price)


# Delivery, batches and order, equal on both clients


def test_each_update_reaches_the_caller_in_the_order_the_messages_arrived(
    subscriber: Subscriber,
):
    opened(
        subscriber,
        messages.feed_data(messages.quote("MSFT", bidPrice=2, askPrice=3)),
        messages.feed_data(messages.quote("AAPL", bidPrice=4, askPrice=5)),
        messages.feed_data(messages.quote("MSFT", bidPrice=6, askPrice=7)),
    )

    updates = subscriber.take(3)

    assert [summary(u) for u in updates] == [
        ("MSFT", Decimal(2), Decimal(3)),
        ("AAPL", Decimal(4), Decimal(5)),
        ("MSFT", Decimal(6), Decimal(7)),
    ]
    assert all(type(u) is StockQuoteUpdate for u in updates)


def test_a_batch_gives_one_update_per_symbol_in_the_messages_order(subscriber: Subscriber):
    opened(
        subscriber,
        messages.feed_data(
            messages.quote("MSFT", bidPrice=1),
            messages.quote("AAPL", bidPrice=2),
            messages.quote("MSFT", bidPrice=3),
        ),
        messages.feed_data(messages.quote("AAPL", bidPrice=4)),
    )

    updates = subscriber.take(4)

    assert [(u.symbol, u.bid_price) for u in updates] == [
        ("MSFT", Decimal(1)),
        ("AAPL", Decimal(2)),
        ("MSFT", Decimal(3)),
        ("AAPL", Decimal(4)),
    ]


def test_the_client_caller_receives_updates_in_the_calling_thread(sync_subscriber: Subscriber):
    opened(sync_subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    quotes = sync_subscriber.sync_quotes()

    received = [(threading.get_ident(), update.symbol) for update in [next(quotes)]]

    assert received == [(threading.get_ident(), "AAPL")]


def test_another_task_runs_while_an_async_caller_awaits_the_next_update(
    async_subscriber: Subscriber,
):
    # GIVEN an open stream on a clock whose waits never end on their own, and no update yet
    opened(async_subscriber)
    clock = async_subscriber.hold()
    quotes = async_subscriber.async_quotes()
    ran: list[str] = []

    async def other_task() -> None:
        await clock.waiting()
        ran.append("other task")
        async_subscriber.stream.text(messages.feed_data(messages.quote("AAPL", bidPrice=1)))

    async def caller() -> StockQuoteUpdate:
        task = asyncio.ensure_future(other_task())
        update = await anext(quotes)
        await task
        return update

    # WHEN the caller awaits while the other task waits for the wait to begin, then feeds it
    update = async_subscriber.run(caller())

    # THEN the other task ran during the await, and its message is the update
    assert ran == ["other task"]
    assert summary(update) == ("AAPL", Decimal(1), None)


# The model


def test_prices_are_exact_decimals_sizes_ints_and_times_aware_utc(subscriber: Subscriber):
    opened(subscriber, EXACT)

    (update,) = subscriber.take(1)

    assert update.symbol == "AAPL"
    assert (update.bid_price, update.ask_price) == (Decimal("150.1250"), Decimal("150.1300"))
    assert str(update.bid_price) == "150.1250"
    assert (update.bid_size, update.ask_size) == (300, 2)
    assert type(update.bid_size) is int
    assert update.bid_time == datetime.datetime(2023, 11, 14, 22, 13, 20, 123000, tzinfo=UTC)
    assert update.ask_time == datetime.datetime(2023, 11, 14, 22, 13, 20, 200000, tzinfo=UTC)


def test_raw_is_the_event_as_received_with_the_keys_the_model_does_not_declare(
    subscriber: Subscriber,
):
    opened(subscriber, EXACT)

    (update,) = subscriber.take(1)

    assert update.raw == {
        "eventType": "Quote",
        "eventSymbol": "AAPL",
        "bidPrice": Decimal("150.1250"),
        "bidSize": Decimal("300.0"),
        "bidTime": 1700000000123,
        "askPrice": "150.1300",
        "askSize": 2,
        "askTime": Decimal("1.7000000002E12"),
        "bidExchangeCode": "Q",
    }


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(messages.quote("AAPL"), id="absent"),
        pytest.param(
            messages.quote(
                "AAPL",
                bidPrice=None,
                bidSize=None,
                bidTime=None,
                askPrice="",
                askSize="",
                askTime="",
            ),
            id="null-or-empty",
        ),
        pytest.param(
            messages.quote(
                "AAPL",
                bidPrice="NaN",
                bidSize="NaN",
                bidTime="NaN",
                askPrice="NaN",
                askSize="NaN",
                askTime="NaN",
            ),
            id="nan-text",
        ),
    ],
)
def test_a_field_the_message_does_not_carry_reads_none(
    subscriber: Subscriber, event: dict[str, object]
):
    opened(subscriber, messages.feed_data(event))

    (update,) = subscriber.take(1)

    assert update.symbol == "AAPL"
    assert [getattr(update, name) for name in declared_fields(StockQuoteUpdate)[1:]] == [None] * 6


def test_dxlinks_bare_nan_reads_none(subscriber: Subscriber):
    bare = (
        '{"type": "FEED_DATA", "channel": 1, "data": [{"eventType": "Quote",'
        ' "eventSymbol": "AAPL", "bidPrice": NaN, "askPrice": 1.5}]}'
    )
    opened(subscriber, bare)

    (update,) = subscriber.take(1)

    assert (update.bid_price, update.ask_price) == (None, Decimal("1.5"))


def test_an_update_holds_only_what_its_message_carries(subscriber: Subscriber):
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1, askPrice=2)),
        messages.feed_data(messages.quote("AAPL", bidPrice=3)),
    )

    first, second = subscriber.take(2)

    assert summary(first) == ("AAPL", Decimal(1), Decimal(2))
    assert summary(second) == ("AAPL", Decimal(3), None)


def value_type(annotation: object) -> object:
    """The annotation's one type, ``None`` left out: an update's ``symbol`` is typed without it."""
    (kind,) = [arg for arg in typing.get_args(annotation) or (annotation,) if arg is not type(None)]
    return kind


def test_the_fields_shared_with_stock_quote_have_its_names_and_number_types():
    shared = ("symbol", "bid_price", "bid_size", "ask_price", "ask_size")
    update_hints = typing.get_type_hints(StockQuoteUpdate)
    quote_hints = typing.get_type_hints(StockQuote)

    assert set(shared) <= set(declared_fields(StockQuote))
    assert {name: value_type(update_hints[name]) for name in shared} == {
        name: value_type(quote_hints[name]) for name in shared
    }


# A field that can't convert ends the subscription


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        pytest.param(
            {"bidPrice": "abc"}, "StockQuoteUpdate.bid_price: expected a decimal number", id="price"
        ),
        pytest.param(
            {"askPrice": "Infinity"},
            "StockQuoteUpdate.ask_price: expected a decimal number",
            id="infinity",
        ),
        pytest.param(
            {"bidSize": 1.5}, "StockQuoteUpdate.bid_size: expected a whole number", id="size"
        ),
        pytest.param(
            {"askTime": 1.5},
            "StockQuoteUpdate.ask_time: expected a whole number of milliseconds since the epoch",
            id="time-fraction",
        ),
        pytest.param(
            {"bidTime": "soon"},
            "StockQuoteUpdate.bid_time: expected a whole number of milliseconds since the epoch",
            id="time-text",
        ),
        pytest.param({"bidTime": True}, "StockQuoteUpdate.bid_time", id="time-bool"),
        pytest.param(
            {"bidTime": LAST_MILLISECOND + 1},
            "StockQuoteUpdate.bid_time: expected a whole number of milliseconds since the epoch",
            id="time-after-9999",
        ),
        pytest.param(
            {"askTime": FIRST_MILLISECOND - 1},
            "StockQuoteUpdate.ask_time: expected a whole number of milliseconds since the epoch",
            id="time-before-year-1",
        ),
        pytest.param(
            {"eventSymbol": {"s": "AAPL"}},
            "StockQuoteUpdate.symbol: expected a string",
            id="symbol-object",
        ),
        pytest.param(
            {"eventSymbol": ["AAPL"]},
            "StockQuoteUpdate.symbol: expected a string",
            id="symbol-list",
        ),
    ],
)
def test_a_field_that_cannot_convert_raises_naming_it_and_closes_the_connection(
    subscriber: Subscriber, fields: dict[str, object], message: str
):
    opened(subscriber, messages.feed_data(messages.quote("AAPL", **fields)))

    with pytest.raises(UnreadableFieldError, match=f"^{message}"):
        subscriber.next_update()

    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.next_update() is None


def test_an_unreadable_event_loses_the_other_updates_of_its_message(subscriber: Subscriber):
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1), messages.quote("MSFT", bidSize=1.5)),
    )

    with pytest.raises(UnreadableFieldError, match=r"^StockQuoteUpdate\.bid_size"):
        subscriber.next_update()

    assert subscriber.next_update() is None


@pytest.mark.parametrize("value", ["1E+999999", "-1E+999999"])
def test_a_time_with_a_huge_exponent_raises_at_once(subscriber: Subscriber, value: str):
    # Written into the text, since json.dumps can't write a Decimal; it decodes as one.
    opened(
        subscriber,
        '{"type": "FEED_DATA", "channel": 1, "data":'
        f' [{{"eventType": "Quote", "eventSymbol": "AAPL", "bidTime": {value}}}]}}',
    )
    started = time.monotonic()

    with pytest.raises(
        UnreadableFieldError,
        match=r"^StockQuoteUpdate\.bid_time: expected a whole number of milliseconds since the epoch",
    ):
        subscriber.next_update()

    assert time.monotonic() - started < LIMIT


def test_the_first_and_last_millisecond_a_datetime_holds_read():
    update = update_from_event(
        messages.quote("AAPL", bidTime=FIRST_MILLISECOND, askTime=Decimal(LAST_MILLISECOND)), "AAPL"
    )

    assert update.bid_time == datetime.datetime(1, 1, 1, tzinfo=UTC)
    assert update.ask_time == datetime.datetime(9999, 12, 31, 23, 59, 59, 999000, tzinfo=UTC)


# A share-class symbol: the stream spells BRK.B as BRK/B


def test_a_share_class_quote_reaches_the_caller_under_the_symbol_asked(subscriber: Subscriber):
    # GIVEN a subscription to BRK.B and AAPL, and the stream's quotes for BRK/B and AAPL
    subscriber.prepare(("BRK.B", "AAPL"))
    subscriber.stream.text(
        messages.feed_data(messages.quote("BRK/B", bidPrice=1), messages.quote("AAPL", bidPrice=2))
    )
    subscriber.subscribe(["BRK.B", "AAPL"])

    # WHEN the caller reads both updates
    brk, aapl = subscriber.take(2)

    # THEN BRK/B's update reads BRK.B, AAPL's AAPL, and .raw keeps the stream's spelling
    assert [summary(brk), summary(aapl)] == [
        ("BRK.B", Decimal(1), None),
        ("AAPL", Decimal(2), None),
    ]
    assert brk.raw["eventSymbol"] == "BRK/B"


@pytest.mark.parametrize("sent", ["BRK.B", "BRK/A", "BRKB"])
def test_a_quote_under_a_spelling_not_subscribed_is_dropped(
    subscriber: Subscriber, caplog: pytest.LogCaptureFixture, sent: str
):
    # GIVEN a subscription to BRK.B, and a quote under another spelling before BRK/B's
    caplog.set_level(logging.DEBUG)
    subscriber.prepare(("BRK.B",))
    subscriber.stream.text(
        messages.feed_data(messages.quote(sent, bidPrice=9)),
        messages.feed_data(messages.quote("BRK/B", bidPrice=1)),
    )
    subscriber.subscribe("BRK.B")

    # WHEN the caller reads the next update
    (update,) = subscriber.take(1)

    # THEN it is BRK/B's, and the other spelling's quote was dropped
    assert summary(update) == ("BRK.B", Decimal(1), None)
    assert f"Quote stream: dropped a quote for {sent!r}, which isn't subscribed" in [
        r.getMessage() for r in caplog.records
    ]


# Other kinds, other event types and unsubscribed symbols are dropped


def test_unknown_kinds_and_unsubscribed_symbols_deliver_nothing_and_log_only_at_debug(
    subscriber: Subscriber, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    opened(
        subscriber,
        messages.text({"type": "SOMETHING_NEW", "channel": 0, "detail": "x"}),
        messages.FEED_CONFIG,
        messages.KEEPALIVE,
        messages.feed_data(
            messages.quote("TSLA", bidPrice=9),
            {"eventType": "Trade", "eventSymbol": "AAPL", "price": 9},
            ["Quote", ["AAPL", 9]],
        ),
        messages.text({"type": "FEED_DATA", "channel": 3, "data": [messages.quote("AAPL")]}),
        messages.feed_data(messages.quote("AAPL", bidPrice=1)),
    )

    (update,) = subscriber.take(1)

    assert summary(update) == ("AAPL", Decimal(1), None)
    streaming = [r for r in caplog.records if r.name == "greenrobin_stocks._streaming.protocol"]
    assert {(r.levelno, r.getMessage()) for r in streaming} == {
        (logging.DEBUG, "Quote stream: dropped a message of kind 'SOMETHING_NEW'"),
        (logging.DEBUG, "Quote stream: dropped a quote for 'TSLA', which isn't subscribed"),
        (logging.DEBUG, "Quote stream: dropped an event of type 'Trade'"),
        (logging.DEBUG, "Quote stream: dropped a data item that isn't an event"),
    }


def test_a_dropped_records_server_values_are_escaped_and_cut_to_80_characters(
    subscriber: Subscriber, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    long = "X" * 1000
    forged = "A\nINFO forged line"
    opened(
        subscriber,
        messages.text({"type": long, "channel": 0}),
        messages.text({"type": forged, "channel": 0}),
        messages.feed_data(
            messages.quote(long, bidPrice=9),
            {"eventType": {"nested": long}, "eventSymbol": "AAPL"},
        ),
        messages.feed_data(messages.quote("AAPL", bidPrice=1)),
    )

    subscriber.take(1)

    streaming = [r for r in caplog.records if r.name == "greenrobin_stocks._streaming.protocol"]
    assert [r.getMessage() for r in streaming] == [
        f"Quote stream: dropped a message of kind '{'X' * 79}",
        "Quote stream: dropped a message of kind 'A\\nINFO forged line'",
        f"Quote stream: dropped a quote for '{'X' * 79}, which isn't subscribed",
        f"Quote stream: dropped an event of type {repr({'nested': long})[:80]}",
    ]
    # A handler that writes ``record.args`` gets no more than the message shows.
    assert [r.args for r in streaming] == [
        (f"'{'X' * 79}",),
        ("'A\\nINFO forged line'",),
        (f"'{'X' * 79}",),
        (repr({"nested": long})[:80],),
    ]


@pytest.mark.parametrize("channel", [True, 1.0], ids=["true", "1.0"])
def test_feed_data_on_a_channel_equal_to_the_feeds_only_by_value_delivers_nothing(
    subscriber: Subscriber, channel: object
):
    # GIVEN data on a channel that compares equal to 1 but isn't the integer 1
    opened(
        subscriber,
        messages.text(
            {"type": "FEED_DATA", "channel": channel, "data": [messages.quote("AAPL", bidPrice=9)]}
        ),
        messages.feed_data(messages.quote("AAPL", bidPrice=1)),
    )

    (update,) = subscriber.take(1)

    assert summary(update) == ("AAPL", Decimal(1), None)
