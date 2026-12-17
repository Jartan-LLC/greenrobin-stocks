"""The option lookups' response models, and the chain reference a lookup searches."""

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

from greenrobin_stocks._inputs.time_input import check_day
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    converted_field,
    count_field,
    date_field,
    guaranteed,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


def read_date_list(value: Any) -> list[datetime.date]:
    """Read a list of ``YYYY-MM-DD`` strings, each by ``check_day``'s rule for a string."""
    if not isinstance(value, list):
        msg = "expected a list of dates"
        raise TypeError(msg)
    items = cast("list[object]", value)
    if not all(isinstance(item, str) for item in items):
        msg = "expected a list of strings"
        raise TypeError(msg)
    return [check_day(item, "expiration_dates") for item in items]


class OptionTickSchedule(Model):
    """The tick sizes option prices move in, below and above a cutoff price.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        above_tick: The increment for a price at or above ``cutoff_price``.
        below_tick: The increment for a price below ``cutoff_price``.
        cutoff_price: The price where the increment changes.
    """

    above_tick: Decimal | None = number_field()
    below_tick: Decimal | None = number_field()
    cutoff_price: Decimal | None = number_field()


class OptionChainUnderlying(Model):
    """One underlying instrument of an option chain, and how many of it one contract covers.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        id: The id of this underlying entry.
        instrument: The URL of the underlying instrument.
        quantity: How many of the instrument one contract covers.
    """

    id: str | None = id_field()
    instrument: str | None = text_field()
    quantity: int | None = count_field()


class OptionChain(Model):
    """A symbol's option chain: its expiration dates, multiplier and tick sizes.

    ``id`` is always set: the read refuses a chain without one. Every other field is ``None``
    when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        id: The chain's id.
        symbol: The chain's symbol.
        can_open_position: Whether a new position can be opened on the chain.
        expiration_dates: The expiration dates options of the chain trade on.
        trade_value_multiplier: The number of shares one contract stands for.
        underlying_instruments: The chain's underlying instruments.
        min_ticks: The tick sizes of a single-leg order's price.
        min_ticks_multileg: The tick sizes of a multi-leg order's price.
        extended_hours_state: Whether the chain trades in extended hours, such as
            ``"enabled"``.
        late_close_state: Whether the chain trades after the regular close, such as
            ``"disabled"``.
        settle_on_open: Whether options of the chain settle at the open.
    """

    id: str = guaranteed(id_field())
    symbol: str | None = text_field()
    can_open_position: bool | None = boolean_field()
    expiration_dates: list[datetime.date] | None = converted_field(
        read_date_list, "a list of dates (YYYY-MM-DD)"
    )
    trade_value_multiplier: Decimal | None = number_field()
    underlying_instruments: list[OptionChainUnderlying] | None = model_list_field(
        OptionChainUnderlying
    )
    min_ticks: OptionTickSchedule | None = model_field(OptionTickSchedule)
    min_ticks_multileg: OptionTickSchedule | None = model_field(OptionTickSchedule)
    extended_hours_state: str | None = text_field()
    late_close_state: str | None = text_field()
    settle_on_open: bool | None = boolean_field()


class OptionInstrument(Model):
    """One option contract: its chain, expiration date, strike, type and tick sizes.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        id: The option's id.
        chain_id: The id of its chain.
        url: The option's URL, which an order names it by.
        chain_symbol: The symbol of its chain.
        type: ``"call"`` or ``"put"``.
        state: Whether it is listed, such as ``"active"``.
        tradability: Whether it can be traded, such as ``"tradable"``.
        rhs_tradability: Whether it can be traded on Robinhood, such as ``"tradable"``.
        underlying_type: The kind of underlying, such as ``"equity"``.
        expiration_date: The day it expires.
        issue_date: The day it was issued.
        strike_price: The strike price.
        trade_value_multiplier: The number of shares one contract stands for.
        min_ticks: The tick sizes of its price.
        created_at: When Robinhood created the record.
        updated_at: When Robinhood last updated the record.
        sellout_datetime: When positions in it start being closed before expiration.
        expiration_datetime: When it expires.
        formatted_strike_price: Robinhood's ``formatted_strike_price`` value, as text.
        long_strategy_code: Robinhood's ``long_strategy_code`` value, as text.
        original_expiration_date: Robinhood's ``original_expiration_date`` value, a date.
        short_strategy_code: Robinhood's ``short_strategy_code`` value, as text.
    """

    id: str | None = id_field()
    chain_id: str | None = id_field()
    url: str | None = text_field()
    chain_symbol: str | None = text_field()
    type: str | None = text_field()
    state: str | None = text_field()
    tradability: str | None = text_field()
    rhs_tradability: str | None = text_field()
    underlying_type: str | None = text_field()
    expiration_date: datetime.date | None = date_field()
    issue_date: datetime.date | None = date_field()
    strike_price: Decimal | None = number_field()
    trade_value_multiplier: Decimal | None = number_field()
    min_ticks: OptionTickSchedule | None = model_field(OptionTickSchedule)
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    sellout_datetime: datetime.datetime | None = timestamp_field()
    expiration_datetime: datetime.datetime | None = timestamp_field()
    formatted_strike_price: str | None = text_field()
    long_strategy_code: str | None = text_field()
    original_expiration_date: datetime.date | None = date_field()
    short_strategy_code: str | None = text_field()


@dataclass(frozen=True)
class FoundOption:
    """An option a lookup found, with the ``id`` and ``url`` the lookup checked it has.

    Attributes:
        option: The option record, as the lookup read it.
        id: The record's ``id``.
        url: The record's ``url``, which an order names the option by.
    """

    option: OptionInstrument
    id: str
    url: str


@dataclass(frozen=True)
class ChainRef:
    """One chain a lookup searches.

    Attributes:
        id: The chain's id.
        symbol: The chain's symbol: for a stock, the stock's symbol.
        record: The chain record, when the resolver has already read it.
    """

    id: str
    symbol: str
    record: OptionChain | None = None
