"""The watchlists' response models."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    id_field,
    model_field,
    number_field,
    text_field,
    timestamp_field,
)


class Watchlist(Model):
    """One of the login's watchlists.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``. This field came back ``null`` in every live
    read, so it stays in ``.raw``: ``display_description``.

    Attributes:
        id: The list's id.
        display_name: The list's name, as the caller names it to read or edit it.
        item_count: How many items the list holds.
        created_at: When the list was created.
        updated_at: When the list last changed.
    """

    id: str | None = id_field()
    display_name: str | None = text_field()
    item_count: int | None = count_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()


class WatchlistItem(Model):
    """One item of a watchlist: a stock or another object, with its market data.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty, as for an
    item that isn't a stock. Fields not listed here stay reachable through ``.raw``. These
    fields came back ``null`` in every live read, so they stay in ``.raw``: ``open_price``
    and ``total_return_percentage``.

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
        high: The day's high.
        low: The day's low.
        high_52_weeks: The 52-week high.
        low_52_weeks: The 52-week low.
        market_cap: The market capitalization.
        pe_ratio: The price-to-earnings ratio.
        average_volume: The average volume.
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
    high: Decimal | None = number_field()
    low: Decimal | None = number_field()
    high_52_weeks: Decimal | None = number_field()
    low_52_weeks: Decimal | None = number_field()
    market_cap: Decimal | None = number_field()
    pe_ratio: Decimal | None = number_field()
    average_volume: Decimal | None = number_field()
    one_day_dollar_change: Decimal | None = number_field()
    one_day_percent_change: Decimal | None = number_field()
    one_day_rolling_dollar_change: Decimal | None = number_field()
    one_day_rolling_percent_change: Decimal | None = number_field()
    volume: int | None = count_field()
    open_positions: int | None = count_field()
    holdings: bool | None = boolean_field()


class OptionWatchlistPrice(Model):
    """A price on an options watchlist item: an amount and its currency.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        amount: The amount.
        currency_code: The currency's code, such as ``"USD"``.
        currency_id: The currency's id.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()
    currency_id: str | None = id_field()


class OptionWatchlistItem(Model):
    """One item of an options watchlist: an option strategy, with its prices.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        id: The item's id.
        list_id: The id of the list holding it.
        object_id: The id of the object the item names.
        object_type: The kind of object, as Robinhood names it.
        owner_type: The kind of owner, as Robinhood names it.
        strategy: The option strategy, as Robinhood names it.
        strategy_code: The strategy's code, as Robinhood writes it.
        chain_symbol: The symbol of the strategy's option chain.
        name: The item's name.
        created_at: When the item was added.
        updated_at: When the item last changed.
        weight: The item's weight in the list.
        open_price: The item's open price.
        open_price_direction: The direction of the open price, as Robinhood names it.
        open_price_without_tvm: The item's open price without TVM, as Robinhood names it.
    """

    id: str | None = id_field()
    list_id: str | None = id_field()
    object_id: str | None = id_field()
    object_type: str | None = text_field()
    owner_type: str | None = text_field()
    strategy: str | None = text_field()
    strategy_code: str | None = text_field()
    chain_symbol: str | None = text_field()
    name: str | None = text_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    weight: Decimal | None = number_field()
    open_price: OptionWatchlistPrice | None = model_field(OptionWatchlistPrice)
    open_price_direction: str | None = text_field()
    open_price_without_tvm: OptionWatchlistPrice | None = model_field(OptionWatchlistPrice)


class WatchlistEdit(Model):
    """Robinhood's reply to one symbol added to or removed from a watchlist.

    No field is declared, because the fields of Robinhood's reply aren't known; the whole
    reply is in ``.raw``.
    """


class WatchlistOwner(Model):
    """The user's profile, read only for its id, which is sent as a new list's owner.

    Not exported.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        id: The user's id.
    """

    id: str | None = id_field()
