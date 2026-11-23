"""The lookups' response models."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    date_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class StockInstrument(Model):
    """A stock's instrument record: what Robinhood holds on one tradable security.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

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


class StockQuote(Model):
    """A stock's quote: its latest bid, ask and trade prices.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        symbol: The ticker.
        ask_price: The best ask.
        ask_size: The number of shares at the best ask.
        venue_ask_time: When the venue last set the ask.
        bid_price: The best bid.
        bid_size: The number of shares at the best bid.
        venue_bid_time: When the venue last set the bid.
        last_trade_price: The price of the last trade in regular hours.
        venue_last_trade_time: When that trade took place.
        last_extended_hours_trade_price: The price of the last trade in extended hours.
        last_non_reg_trade_price: The price of the last non-regular-hours trade.
        venue_last_non_reg_trade_time: When that trade took place.
        previous_close: The previous session's closing price.
        adjusted_previous_close: The previous close, adjusted for corporate actions.
        previous_close_date: The day of the previous close.
        trading_halted: Whether trading is halted.
        has_traded: Whether the stock has traded.
        updated_at: When Robinhood last updated the quote.
        instrument: The URL of the stock's instrument.
        instrument_id: The id of the stock's instrument.
        state: Whether the instrument is listed, such as ``"active"``.
    """

    symbol: str | None = text_field()
    ask_price: Decimal | None = number_field()
    ask_size: int | None = count_field()
    venue_ask_time: datetime.datetime | None = timestamp_field()
    bid_price: Decimal | None = number_field()
    bid_size: int | None = count_field()
    venue_bid_time: datetime.datetime | None = timestamp_field()
    last_trade_price: Decimal | None = number_field()
    venue_last_trade_time: datetime.datetime | None = timestamp_field()
    last_extended_hours_trade_price: Decimal | None = number_field()
    last_non_reg_trade_price: Decimal | None = number_field()
    venue_last_non_reg_trade_time: datetime.datetime | None = timestamp_field()
    previous_close: Decimal | None = number_field()
    adjusted_previous_close: Decimal | None = number_field()
    previous_close_date: datetime.date | None = date_field()
    trading_halted: bool | None = boolean_field()
    has_traded: bool | None = boolean_field()
    updated_at: datetime.datetime | None = timestamp_field()
    instrument: str | None = text_field()
    instrument_id: str | None = id_field()
    state: str | None = text_field()


class PricebookPrice(Model):
    """The price of one pricebook level.

    Attributes:
        amount: The price.
        currency_code: The price's currency, such as ``"USD"``.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()


class PricebookLevel(Model):
    """One level of a pricebook: the shares offered or bid at one price.

    Attributes:
        side: ``"ask"`` or ``"bid"``.
        price: The level's price.
        quantity: The number of shares at that price.
    """

    side: str | None = text_field()
    price: PricebookPrice | None = model_field(PricebookPrice)
    quantity: int | None = count_field()


class Pricebook(Model):
    """A stock's pricebook (Level II market data): the asks and bids at each price.

    Robinhood may refuse it to some accounts, which raises ``RequestRefusedError``; which
    accounts it serves isn't confirmed.

    Attributes:
        asks: The ask levels, in Robinhood's order.
        bids: The bid levels, in Robinhood's order.
        instrument_id: The id of the stock's instrument.
        updated_at: When Robinhood took the snapshot.
    """

    asks: list[PricebookLevel] | None = model_list_field(PricebookLevel)
    bids: list[PricebookLevel] | None = model_list_field(PricebookLevel)
    instrument_id: str | None = id_field()
    updated_at: datetime.datetime | None = timestamp_field()
