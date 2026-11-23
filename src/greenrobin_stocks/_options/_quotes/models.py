"""The option market-data model, and a finder result pairing an option with its quote."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass, field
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
    Robinhood sent it.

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
        high_fill_rate_buy_price: The buy price with a high fill rate.
        high_fill_rate_sell_price: The sell price with a high fill rate.
        low_fill_rate_buy_price: The buy price with a low fill rate.
        low_fill_rate_sell_price: The sell price with a low fill rate.
        delta: The delta.
        gamma: The gamma.
        rho: The rho.
        theta: The theta.
        vega: The vega.
        implied_volatility: The implied volatility.
        chance_of_profit_long: The chance of profit of a long position.
        chance_of_profit_short: The chance of profit of a short position.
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
    high_fill_rate_buy_price: Decimal | None = number_field()
    high_fill_rate_sell_price: Decimal | None = number_field()
    low_fill_rate_buy_price: Decimal | None = number_field()
    low_fill_rate_sell_price: Decimal | None = number_field()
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

    ``.quote`` is ``None`` when Robinhood has no market data for the option yet, such as an
    option listed ahead of its issue date: its market-data answer holds ``null`` in the
    option's place.

    ``.option`` and ``.quote`` each keep their own ``.raw``. ``.raw`` here is the option's
    record updated with its market-data entry, so ``result.raw["ask_price"]`` reads the
    entry's ask price. Where both payloads have a key, such as ``state``, ``.raw`` holds
    the market data's. With no quote, ``.raw`` holds the option's record only.

    Attributes:
        option: The option, as the search answered it.
        quote: The option's market data, or ``None`` when Robinhood has none for it.
    """

    option: OptionInstrument
    quote: OptionQuote | None
    _raw: Mapping[str, Any] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Merge the two payloads into the read-only ``.raw``, once."""
        quoted: Mapping[str, Any] = {} if self.quote is None else self.quote.raw
        object.__setattr__(self, "_raw", MappingProxyType({**self.option.raw, **quoted}))

    @property
    def raw(self) -> Mapping[str, Any]:
        """The option's record updated with its market-data entry, read-only."""
        return self._raw
