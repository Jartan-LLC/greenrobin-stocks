# ruff: noqa: N815 -- a model's fields are named as their payload keys, which are camelCase here
"""The futures models: a futures contract and its quote.

Each model rests on its entry of the reachability finding
(``specs/release-4.0.0/futures-and-event-contracts.md``, ``## Futures``). The contract
read's keys are camelCase and the quote read's snake_case, so the fields are too: the model
base names each field as its payload key.
"""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    date_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)

__all__: list[str] = ["FuturesContract", "FuturesQuote"]


class FuturesContract(Model):
    """One futures contract, as ``get_futures_contract`` and the listing read it.

    Robinhood's contract carries no price tick or quantity step. Every field is ``None``
    when Robinhood leaves it out, sends ``null`` or sends ``""``; every other key stays in
    ``.raw``.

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
        settlementStartTime: When settlement starts, a timezone-aware timestamp.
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
    settlementStartTime: datetime.datetime | None = timestamp_field()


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
