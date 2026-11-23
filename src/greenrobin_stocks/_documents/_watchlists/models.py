"""The watchlists' response models."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)


class Watchlist(Model):
    """One of the login's watchlists.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        id: The list's id.
        display_name: The list's name, as the caller names it to read or edit it.
        display_description: The list's description, if it has one.
        item_count: How many items the list holds.
        created_at: When the list was created.
        updated_at: When the list last changed.
    """

    id: str | None = id_field()
    display_name: str | None = text_field()
    display_description: str | None = text_field()
    item_count: int | None = count_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()


class WatchlistItem(Model):
    """One item of a watchlist: a stock or another object, with its market data.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty, as for an
    item that isn't a stock. Fields not listed here stay reachable through ``.raw``.

    Attributes:
        id: The item's id.
        list_id: The id of the list holding it.
        object_id: The id of the object the item names, such as an instrument's.
        object_type: The kind of object, such as ``"instrument"``.
        symbol: The ticker.
        name: The object's name.
        state: Whether it is listed, such as ``"active"``.
        created_at: When the item was added.
        updated_at: When the item last changed.
        weight: The item's weight in the list.
        price: The latest price.
        bid_price: The bid price.
        ask_price: The ask price.
        previous_close: The previous close.
        open_price: The day's open.
        high: The day's high.
        low: The day's low.
        high_52_weeks: The 52-week high.
        low_52_weeks: The 52-week low.
        market_cap: The market capitalization.
        pe_ratio: The price-to-earnings ratio.
        average_volume: The average volume.
        total_return_percentage: The total return, as a percentage.
        one_day_dollar_change: The day's change in dollars.
        one_day_percent_change: The day's change, as a percentage.
        one_day_rolling_dollar_change: The change over the last day, in dollars.
        one_day_rolling_percent_change: The change over the last day, as a percentage.
        volume: The day's volume.
        open_positions: How many open positions the login holds in it.
        holdings: Whether the login holds it.
    """

    id: str | None = id_field()
    list_id: str | None = id_field()
    object_id: str | None = text_field()
    object_type: str | None = text_field()
    symbol: str | None = text_field()
    name: str | None = text_field()
    state: str | None = text_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    weight: Decimal | None = number_field()
    price: Decimal | None = number_field()
    bid_price: Decimal | None = number_field()
    ask_price: Decimal | None = number_field()
    previous_close: Decimal | None = number_field()
    open_price: Decimal | None = number_field()
    high: Decimal | None = number_field()
    low: Decimal | None = number_field()
    high_52_weeks: Decimal | None = number_field()
    low_52_weeks: Decimal | None = number_field()
    market_cap: Decimal | None = number_field()
    pe_ratio: Decimal | None = number_field()
    average_volume: Decimal | None = number_field()
    total_return_percentage: Decimal | None = number_field()
    one_day_dollar_change: Decimal | None = number_field()
    one_day_percent_change: Decimal | None = number_field()
    one_day_rolling_dollar_change: Decimal | None = number_field()
    one_day_rolling_percent_change: Decimal | None = number_field()
    volume: int | None = count_field()
    open_positions: int | None = count_field()
    holdings: bool | None = boolean_field()


class WatchlistEdit(Model):
    """Robinhood's reply to one symbol added to or removed from a watchlist.

    No field is declared, because the fields of Robinhood's reply aren't known; the whole
    reply is in ``.raw``.
    """
