"""The option market-data model, a finder result with its quote, and the chainless marker."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from greenrobin_stocks._models.base import (
    Model,
    count_field,
    date_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._options._lookups import OptionInstrument


class OptionQuote(Model):
    """One option's market data: its prices, greeks and chances of profit.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the market-data entry as
    Robinhood sent it. Robinhood has sent ``null`` for these, so they are not modelled; read
    them from ``.raw``: ``high_fill_rate_buy_price``, ``high_fill_rate_sell_price``,
    ``low_fill_rate_buy_price`` and ``low_fill_rate_sell_price``.

    Attributes:
        instrument: The URL of the option the entry is for.
        symbol: The symbol of the option's chain.
        occ_symbol: The option's OCC symbol.
        state: Whether the option is listed, such as ``"active"``.
        pricing_model: The model the greeks were computed with.
        instrument_id: The id of the option the entry is for.
        previous_close_date: The day of the previous close.
        updated_at: When Robinhood last updated the entry.
        adjusted_mark_price: The mark price, adjusted.
        adjusted_mark_price_round_down: The adjusted mark price, rounded down.
        ask_price: The ask price.
        bid_price: The bid price.
        break_even_price: The underlying's price at which the option breaks even.
        high_price: The day's high price.
        low_price: The day's low price.
        last_trade_price: The last trade's price.
        mark_price: The mark price.
        previous_close_price: The previous close's price.
        delta: The delta.
        gamma: The gamma.
        rho: The rho.
        theta: The theta.
        vega: The vega.
        implied_volatility: The implied volatility.
        chance_of_profit_long: The chance of profit of a long position, a fraction from 0
            to 1.
        chance_of_profit_short: The chance of profit of a short position, a fraction from 0
            to 1.
        ask_size: The number of contracts at the ask.
        bid_size: The number of contracts at the bid.
        last_trade_size: The number of contracts in the last trade.
        open_interest: The number of open contracts.
        volume: The day's volume, in contracts.
    """

    instrument: str | None = text_field()
    symbol: str | None = text_field()
    occ_symbol: str | None = text_field()
    state: str | None = text_field()
    pricing_model: str | None = text_field()
    instrument_id: str | None = id_field()
    previous_close_date: datetime.date | None = date_field()
    updated_at: datetime.datetime | None = timestamp_field()
    adjusted_mark_price: Decimal | None = number_field()
    adjusted_mark_price_round_down: Decimal | None = number_field()
    ask_price: Decimal | None = number_field()
    bid_price: Decimal | None = number_field()
    break_even_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    last_trade_price: Decimal | None = number_field()
    mark_price: Decimal | None = number_field()
    previous_close_price: Decimal | None = number_field()
    delta: Decimal | None = number_field()
    gamma: Decimal | None = number_field()
    rho: Decimal | None = number_field()
    theta: Decimal | None = number_field()
    vega: Decimal | None = number_field()
    implied_volatility: Decimal | None = number_field()
    chance_of_profit_long: Decimal | None = number_field()
    chance_of_profit_short: Decimal | None = number_field()
    ask_size: int | None = count_field()
    bid_size: int | None = count_field()
    last_trade_size: int | None = count_field()
    open_interest: int | None = count_field()
    volume: int | None = count_field()


@dataclass(frozen=True)
class QuotedOption:
    """An option a finder found, with its market data.

    ``.raw`` holds the two payloads, each under its own key and neither merged into the
    other: ``"option"``, the option's record (``.option.raw``), and ``"quote"``, its
    market-data entry (``.quote.raw``), or ``None`` with no quote. So a key both carry, such
    as ``state``, keeps each value: ``result.raw["option"]["state"]`` and
    ``result.raw["quote"]["state"]``.

    Attributes:
        option: The option, as the search answered it.
        quote: The option's market data; ``None`` when Robinhood has none for it yet, such as
            for an option listed ahead of its issue date.
    """

    option: OptionInstrument
    quote: OptionQuote | None

    @property
    def raw(self) -> Mapping[str, Any]:
        """The two payloads, under ``"option"`` and ``"quote"``, read-only."""
        # Built on each read: a mappingproxy kept in the instance would refuse pickle and
        # deepcopy.
        quoted = None if self.quote is None else self.quote.raw
        return MappingProxyType({"option": self.option.raw, "quote": quoted})


@dataclass(frozen=True)
class NoTradableChain:
    """A ticker with no tradable option chain, in the place of its results.

    The multi-ticker finders, such as ``find_options_by_expiration``, give this marker for
    such a ticker, as they give ``UnknownSymbol`` for a ticker Robinhood doesn't know, and
    return the other tickers' results around it. Keep the results with
    ``isinstance(entry, QuotedOption)``.

    Attributes:
        symbol: The symbol as it was sent: trimmed and upper-cased.
    """

    symbol: str
