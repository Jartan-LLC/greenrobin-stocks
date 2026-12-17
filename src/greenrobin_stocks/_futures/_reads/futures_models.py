"""The futures models: a contract and its quote; the account, its positions, orders and P&L.

Each model follows the shape of Robinhood's answer to its read. The quote read's keys are
snake_case and every other read's camelCase. Every field is snake_case: a field whose key is
camelCase reads it through its class's ``keys``, and its Attributes entry names the key.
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
    guaranteed,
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


class FuturesContract(
    Model,
    keys={
        "product_id": "productId",
        "display_symbol": "displaySymbol",
        "expiration_mmy": "expirationMmy",
        "settlement_date": "settlementDate",
        "customer_last_close_date": "customerLastCloseDate",
        "first_trade_date": "firstTradeDate",
        "settlement_start_time": "settlementStartTime",
    },
):
    """One futures contract, as the contract reads return it.

    The contract reads are ``get_futures_contract``, ``get_futures_contract_by_id`` and
    ``get_futures_contracts``. Robinhood's contract carries no price tick or quantity step.
    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``; every
    other key stays in ``.raw``.

    Attributes:
        id: The contract's id, a hyphenated UUID: the ``contract_id`` other methods take.
        product_id: The id of the contract's product, a hyphenated UUID; Robinhood's
            ``productId``.
        symbol: The full symbol, as text, such as ``"/ESZ26:XCME"``.
        display_symbol: The symbol as shown, as text, such as ``"/ESZ26"``; Robinhood's
            ``displaySymbol``.
        description: The contract's description, as text.
        multiplier: The contract's multiplier, an exact ``Decimal``.
        expiration_mmy: The expiry's year and month, as six-digit text, such as
            ``"202612"``; Robinhood's ``expirationMmy``.
        expiration: The expiry date.
        settlement_date: The settlement date; Robinhood's ``settlementDate``.
        tradability: Whether the contract trades, as text, such as
            ``"FUTURES_TRADABILITY_TRADABLE"``.
        state: The contract's state, as text, such as ``"FUTURES_STATE_ACTIVE"``.
        customer_last_close_date: The last day a customer may close a position, a date;
            Robinhood's ``customerLastCloseDate``.
        first_trade_date: The first trading day, a date; Robinhood's ``firstTradeDate``.
        settlement_start_time: The time of day settlement starts, a ``datetime.time`` with
            no zone, such as ``datetime.time(8, 30)``: Robinhood's ``settlementStartTime``
            holds a time such as ``"08:30"``, with no date and no time zone.
    """

    id: str | None = id_field()
    product_id: str | None = id_field()
    symbol: str | None = text_field()
    display_symbol: str | None = text_field()
    description: str | None = text_field()
    multiplier: Decimal | None = number_field()
    expiration_mmy: str | None = text_field()
    expiration: datetime.date | None = date_field()
    settlement_date: datetime.date | None = date_field()
    tradability: str | None = text_field()
    state: str | None = text_field()
    customer_last_close_date: datetime.date | None = date_field()
    first_trade_date: datetime.date | None = date_field()
    settlement_start_time: datetime.time | None = converted_field(
        read_time_of_day, "a time of day (HH:MM or HH:MM:SS)"
    )


class FuturesQuote(Model):
    """A futures contract's quote, with exact prices and whole sizes.

    ``instrument_id`` is always set: every quote read refuses a quote naming no id it sent.
    Every other field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``;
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

    instrument_id: str = guaranteed(id_field())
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


class FuturesAccount(
    Model,
    keys={
        "account_type": "accountType",
        "rhs_account_number": "rhsAccountNumber",
        "rhf_account_number": "rhfAccountNumber",
    },
):
    """The login's futures account: its entry of Robinhood's Ceres accounts list.

    Robinhood's answers show no balance or margin field on the list, so none is declared;
    every key Robinhood sends stays in ``.raw``. Every field is ``None`` when Robinhood
    leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        id: The account's id, a hyphenated UUID: the one the account's positions, orders
            and P&L are read under.
        account_type: The kind of account, as text: ``"FUTURES"``; Robinhood's
            ``accountType``.
        rhs_account_number: The number of the Robinhood brokerage account it is tied to, as
            text; Robinhood's ``rhsAccountNumber``.
        rhf_account_number: The account's own futures account number, as text; Robinhood's
            ``rhfAccountNumber``.
    """

    id: str | None = id_field()
    account_type: str | None = text_field()
    rhs_account_number: str | None = text_field()
    rhf_account_number: str | None = text_field()


class FuturesPosition(Model):
    """One position of the futures account, as Robinhood sends it.

    No field is modelled: read a position's fields through ``.raw``.
    """


class FuturesOrder(Model, keys={"order_id": "orderId"}):
    """One futures order, as ``get_all_futures_orders`` and ``cancel_futures_order`` return it.

    Only ``order_id`` is modelled; every other key stays in ``.raw``. ``order_id`` is ``None``
    when Robinhood leaves it out, sends ``null`` or sends ``""``. Robinhood's ``averagePrice``,
    ``createdAt``, ``filledQuantity``, ``orderLegs``, ``orderState``,
    ``positionEffectAtPlacementTime``, ``quantity``, ``realizedPnl``, ``totalCommission``,
    ``totalFee``, ``totalGoldSavings`` and ``updatedAt`` aren't attributes: read them from
    ``.raw`` when the answer holds them.

    Attributes:
        order_id: The order's id, a hyphenated UUID; Robinhood's ``orderId``.
    """

    order_id: str | None = id_field()


class FuturesPnl(Model):
    """The futures account's profit, loss and cost basis, as Robinhood sends it.

    No field is modelled: read the answer's fields through ``.raw``.
    """
