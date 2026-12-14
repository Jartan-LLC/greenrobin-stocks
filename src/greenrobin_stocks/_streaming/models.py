"""The quote update model, read from one dxLink ``Quote`` event."""

import datetime
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from greenrobin_stocks._models.base import (
    Model,
    build,
    converted_field,
    count_field,
    number_field,
    set_at_construction,
    text_field,
)

# dxLink's "no value", sent for a price, size or time the event doesn't hold.
_NO_VALUE = "NaN"
_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
_MILLISECOND = datetime.timedelta(milliseconds=1)
# The first and last whole millisecond a datetime holds, from the epoch.
_FIRST = (datetime.datetime.min.replace(tzinfo=datetime.UTC) - _EPOCH) // _MILLISECOND
_LAST = (datetime.datetime.max.replace(tzinfo=datetime.UTC) - _EPOCH) // _MILLISECOND

# Each field and the event key it is read from.
_EVENT_KEYS = {
    "symbol": "eventSymbol",
    "bid_price": "bidPrice",
    "bid_size": "bidSize",
    "bid_time": "bidTime",
    "ask_price": "askPrice",
    "ask_size": "askSize",
    "ask_time": "askTime",
}


def read_epoch_milliseconds(value: object) -> datetime.datetime:
    """Read a whole number of milliseconds since the epoch as an aware UTC ``datetime``.

    Args:
        value: The event's time, an ``int`` or an integral ``Decimal``.

    Returns:
        The time, in UTC.

    Raises:
        TypeError: ``value`` isn't a number.
        ValueError: ``value`` isn't a whole number, or lies outside the years 1 to 9999.
    """
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise TypeError
    # Checked before int(), which builds every digit: 1E+999999 would hold the reader for
    # seconds. A Decimal NaN or infinity is refused before it is compared.
    if (isinstance(value, Decimal) and not value.is_finite()) or not _FIRST <= value <= _LAST:
        raise ValueError
    milliseconds = int(value)
    if milliseconds != value:
        raise ValueError
    return _EPOCH + datetime.timedelta(milliseconds=milliseconds)


class StockQuoteUpdate(Model):
    """One quote update for one stock, as the quote stream sent it.

    An update holds only what its message carries: a field the message leaves out, or
    sends as dxLink's ``NaN`` (no value), reads ``None``, and nothing is filled in from an
    earlier update. Prices are exact ``Decimal`` numbers and sizes ``int``, named as on
    ``StockQuote``. A field sent as dxLink's ``Infinity`` or ``-Infinity`` is a value no
    field can hold: it raises ``UnreadableFieldError`` and ends the stream. Every key of
    the event stays reachable through ``.raw``.

    Attributes:
        symbol: The ticker the update is for.
        bid_price: The best bid.
        bid_size: The number of shares at the best bid.
        bid_time: When the bid was set, in UTC.
        ask_price: The best ask.
        ask_size: The number of shares at the best ask.
        ask_time: When the ask was set, in UTC.
    """

    symbol: str | None = text_field()
    bid_price: Decimal | None = number_field()
    bid_size: int | None = count_field()
    bid_time: datetime.datetime | None = converted_field(read_epoch_milliseconds)
    ask_price: Decimal | None = number_field()
    ask_size: int | None = count_field()
    ask_time: datetime.datetime | None = converted_field(read_epoch_milliseconds)


def update_from_event(event: Mapping[str, Any]) -> StockQuoteUpdate:
    """Build a ``StockQuoteUpdate`` from a ``Quote`` event; ``.raw`` stays the event.

    The event is read through the model base under the model's field names, so conversion
    and its errors are the base's.

    Example:
        >>> from decimal import Decimal
        >>> from greenrobin_stocks._streaming.models import update_from_event
        >>> event = {"eventType": "Quote", "eventSymbol": "AAPL", "bidPrice": Decimal("150.1250"),
        ...          "bidSize": 3, "askPrice": "NaN", "bidTime": 1700000000000}
        >>> update = update_from_event(event)
        >>> update.symbol, update.bid_price, update.bid_size, update.ask_price
        ('AAPL', Decimal('150.1250'), 3, None)
        >>> update.bid_time.isoformat()
        '2023-11-14T22:13:20+00:00'
        >>> update.raw is event
        True

    Args:
        event: One event of a ``FEED_DATA`` message, as decoded.

    Returns:
        The update.

    Raises:
        UnreadableFieldError: A field's value can't be read as its kind.
    """
    fields = {
        name: None if event.get(key) == _NO_VALUE else event.get(key)
        for name, key in _EVENT_KEYS.items()
    }
    update = build(StockQuoteUpdate, fields)
    set_at_construction(update, raw=event)
    return update
