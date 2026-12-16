# ruff: noqa: N815 -- a model's fields are named as their payload keys, which are camelCase here
"""The futures models: a contract and its quote; the account, its positions, orders and P&L.

Each model follows the shape of Robinhood's answer to its read. The quote read's keys are
snake_case and every other read's camelCase, so the fields are too: the model base names
each field as its payload key.
"""

import datetime
import re
from decimal import Decimal
from typing import Any

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    converted_field,
    count_field,
    date_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)

__all__: list[str] = [
    "FuturesAccount",
    "FuturesContract",
    "FuturesOrder",
    "FuturesPnl",
    "FuturesPosition",
    "FuturesQuote",
]

# Not time.fromisoformat: it also reads "0830", "08", fractions and offsets, an offset
# giving an aware time.
_TIME_OF_DAY = re.compile("([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?")


def read_time_of_day(value: Any) -> datetime.time:
    """Read an ``HH:MM`` or ``HH:MM:SS`` string with no zone, as a naive ``datetime.time``."""
    match = _TIME_OF_DAY.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        msg = "expected HH:MM or HH:MM:SS"
        raise ValueError(msg)
    hour, minute, second = match.groups()
    return datetime.time(int(hour), int(minute), int(second or 0))


class FuturesContract(Model):
    """One futures contract, as the contract reads return it.

    The contract reads are ``get_futures_contract``, ``get_futures_contract_by_id`` and
    ``get_futures_contracts``. Robinhood's contract carries no price tick or quantity step.
    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``; every
    other key stays in ``.raw``.

    Attributes:
        id: The contract's id, a hyphenated UUID: the ``contract_id`` other methods take.
        productId: The id of the contract's product, a hyphenated UUID.
        symbol: The full symbol, as text, such as ``"/ESZ26:XCME"``.
        displaySymbol: The symbol as shown, as text, such as ``"/ESZ26"``.
        description: The contract's description, as text.
        multiplier: The contract's multiplier, an exact ``Decimal``.
        expirationMmy: The expiry's year and month, as six-digit text, such as ``"202612"``.
        expiration: The expiry date.
        settlementDate: The settlement date.
        tradability: Whether the contract trades, as text, such as
            ``"FUTURES_TRADABILITY_TRADABLE"``.
        state: The contract's state, as text, such as ``"FUTURES_STATE_ACTIVE"``.
        customerLastCloseDate: The last day a customer may close a position, a date.
        firstTradeDate: The first trading day, a date.
        settlementStartTime: The time of day settlement starts, a ``datetime.time`` with
            no zone, such as ``datetime.time(8, 30)``: Robinhood sends a time such as
            ``"08:30"``, with no date and no time zone.
    """

    id: str | None = id_field()
    productId: str | None = id_field()
    symbol: str | None = text_field()
    displaySymbol: str | None = text_field()
    description: str | None = text_field()
    multiplier: Decimal | None = number_field()
    expirationMmy: str | None = text_field()
    expiration: datetime.date | None = date_field()
    settlementDate: datetime.date | None = date_field()
    tradability: str | None = text_field()
    state: str | None = text_field()
    customerLastCloseDate: datetime.date | None = date_field()
    firstTradeDate: datetime.date | None = date_field()
    settlementStartTime: datetime.time | None = converted_field(read_time_of_day)


class FuturesQuote(Model):
    """A futures contract's quote, with exact prices and whole sizes.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``;
    every other key stays in ``.raw``.

    Attributes:
        instrument_id: The contract's id, a hyphenated UUID.
        symbol: The contract's symbol, as text.
        bid_price: The bid price, an exact ``Decimal``.
        ask_price: The ask price, an exact ``Decimal``.
        last_trade_price: The last trade's price, an exact ``Decimal``.
        bid_size: The number of contracts bid, an ``int``.
        ask_size: The number of contracts offered, an ``int``.
        last_trade_size: The number of contracts of the last trade, an ``int``.
        state: The quote's state, as text.
        out_of_band: Whether the quote is out of band, a boolean.
        updated_at: When the quote was made, a timezone-aware timestamp.
        bid_venue_timestamp: When the venue set the bid, a timezone-aware timestamp.
        ask_venue_timestamp: When the venue set the ask, a timezone-aware timestamp.
        last_trade_venue_timestamp: When the venue recorded the last trade, a timezone-aware
            timestamp.
    """

    instrument_id: str | None = id_field()
    symbol: str | None = text_field()
    bid_price: Decimal | None = number_field()
    ask_price: Decimal | None = number_field()
    last_trade_price: Decimal | None = number_field()
    bid_size: int | None = count_field()
    ask_size: int | None = count_field()
    last_trade_size: int | None = count_field()
    state: str | None = text_field()
    out_of_band: bool | None = boolean_field()
    updated_at: datetime.datetime | None = timestamp_field()
    bid_venue_timestamp: datetime.datetime | None = timestamp_field()
    ask_venue_timestamp: datetime.datetime | None = timestamp_field()
    last_trade_venue_timestamp: datetime.datetime | None = timestamp_field()


class FuturesAccount(Model):
    """The login's futures account: its entry of Robinhood's Ceres accounts list.

    Robinhood's answers show no balance or margin field on the list, so none is declared;
    every key Robinhood sends stays in ``.raw``. Every field is ``None`` when Robinhood
    leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        id: The account's id, a hyphenated UUID: the one the account's positions, orders
            and P&L are read under.
        accountType: The kind of account, as text: ``"FUTURES"``.
        rhsAccountNumber: The number of the Robinhood brokerage account it is tied to, as
            text.
        rhfAccountNumber: The account's own futures account number, as text.
    """

    id: str | None = id_field()
    accountType: str | None = text_field()
    rhsAccountNumber: str | None = text_field()
    rhfAccountNumber: str | None = text_field()


class FuturesPosition(Model):
    """One position of the futures account, as Robinhood sends it.

    No field is modelled: read a position's fields through ``.raw``.
    """


class FuturesOrder(Model):
    """One futures order, as ``get_all_futures_orders`` and ``cancel_futures_order`` return it.

    Only ``orderId`` is modelled; every other key stays in ``.raw``. ``orderId`` is ``None``
    when Robinhood leaves it out, sends ``null`` or sends ``""``. Robinhood's ``averagePrice``,
    ``createdAt``, ``filledQuantity``, ``orderLegs``, ``orderState``,
    ``positionEffectAtPlacementTime``, ``quantity``, ``realizedPnl``, ``totalCommission``,
    ``totalFee``, ``totalGoldSavings`` and ``updatedAt`` aren't attributes: read them from
    ``.raw`` when the answer holds them.

    Attributes:
        orderId: The order's id, a hyphenated UUID.
    """

    orderId: str | None = id_field()


class FuturesPnl(Model):
    """The futures account's profit, loss and cost basis, as Robinhood sends it.

    No field is modelled: read the answer's fields through ``.raw``.
    """
