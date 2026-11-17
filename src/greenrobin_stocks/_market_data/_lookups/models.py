"""The lookups' response models."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    date_field,
    id_field,
    number_field,
    text_field,
)


class StockInstrument(Model):
    """A stock's instrument record: what Robinhood holds on one tradable security.

    Every field may be ``None`` when Robinhood leaves it out. Fields not listed here stay
    reachable through ``.raw``.

    Attributes:
        id: The instrument's id.
        url: The instrument's URL.
        symbol: The ticker.
        name: The full name.
        simple_name: The short name, when Robinhood has one.
        state: Whether it is listed, such as ``"active"``.
        tradability: Whether it can be traded, such as ``"tradable"``.
        type: The kind of security, such as ``"stock"``, ``"etp"`` or ``"adr"``.
        tradable_chain_id: The id of its option chain, if options trade on it.
        quote: The URL of its quote.
        fundamentals: The URL of its fundamentals.
        market: The URL of the market it is listed on.
        margin_initial_ratio: The initial margin requirement, as a fraction.
        maintenance_ratio: The maintenance margin requirement, as a fraction.
        day_trade_ratio: The day-trade margin requirement, as a fraction.
        default_collar_fraction: The default collar on a market order, as a fraction.
        min_tick_size: The smallest price increment, when Robinhood sets one.
        list_date: The day it was listed.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    symbol: str | None = text_field()
    name: str | None = text_field()
    simple_name: str | None = text_field()
    state: str | None = text_field()
    tradability: str | None = text_field()
    type: str | None = text_field()
    tradable_chain_id: str | None = id_field()
    quote: str | None = text_field()
    fundamentals: str | None = text_field()
    market: str | None = text_field()
    margin_initial_ratio: Decimal | None = number_field()
    maintenance_ratio: Decimal | None = number_field()
    day_trade_ratio: Decimal | None = number_field()
    default_collar_fraction: Decimal | None = number_field()
    min_tick_size: Decimal | None = number_field()
    list_date: datetime.date | None = date_field()
