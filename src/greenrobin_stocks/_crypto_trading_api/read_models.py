"""The official Crypto Trading API's read models: the v1 answers, field for field.

Each model keeps the field names Robinhood's v1 answer uses. Numbers read as ``Decimal``:
exactly when Robinhood sends a string, and through a float when it sends a JSON number, so
rounded past about 15 significant digits. A status or a side reads as the text Robinhood
sent, since the API may add values. Every field is ``None`` when Robinhood leaves it out,
sends ``null`` or sends ``""``, and ``.raw`` holds the answer as received.
"""

from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    number_field,
    text_field,
    timestamp_field,
)


class CryptoApiAccount(Model):
    """The crypto trading account the API keys belong to, as the official API reads it.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        account_number: The crypto account's number, as text.
        status: The account's status, as text, such as ``"active"``, ``"deactivated"`` or
            ``"sell_only"``.
        buying_power: The buying power, a ``Decimal`` in ``buying_power_currency``.
        buying_power_currency: The currency of the buying power, as text, such as
            ``"USD"``.
        is_subject_to_tax_withholding: Whether sales are subject to tax withholding, a
            boolean.
        tax_withholding_status: The tax-withholding status, as text, such as ``"none"``.
    """

    account_number: str | None = text_field()
    status: str | None = text_field()
    buying_power: Decimal | None = number_field()
    buying_power_currency: str | None = text_field()
    is_subject_to_tax_withholding: bool | None = boolean_field()
    tax_withholding_status: str | None = text_field()


class CryptoApiTradingPair(Model):
    """One trading pair the official API trades, such as ``"BTC-USD"``, with its increments.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        symbol: The pair's symbol, as text, such as ``"BTC-USD"``.
        asset_code: The code of the asset traded, as text, such as ``"BTC"``.
        quote_code: The code of the currency it is priced in, as text, such as ``"USD"``.
        quote_increment: The step an order's price must be a multiple of, a ``Decimal``.
        asset_increment: The step an order's quantity must be a multiple of, a ``Decimal``.
        min_order_size: The smallest quantity per order, a ``Decimal``.
        max_order_size: The largest quantity per order, a ``Decimal``.
        status: Whether the pair can be traded, as text, such as ``"tradable"``,
            ``"untradable"`` or ``"sellonly"``.
    """

    symbol: str | None = text_field()
    asset_code: str | None = text_field()
    quote_code: str | None = text_field()
    quote_increment: Decimal | None = number_field()
    asset_increment: Decimal | None = number_field()
    min_order_size: Decimal | None = number_field()
    max_order_size: Decimal | None = number_field()
    status: str | None = text_field()


class CryptoApiHolding(Model):
    """One crypto asset the account holds, as the official API reads it.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        account_number: The crypto account's number, as text.
        asset_code: The code of the asset held, as text, such as ``"BTC"``.
        total_quantity: The quantity held, a ``Decimal``.
        quantity_available_for_trading: The quantity that can be sold now, a ``Decimal``.
    """

    account_number: str | None = text_field()
    asset_code: str | None = text_field()
    total_quantity: Decimal | None = number_field()
    quantity_available_for_trading: Decimal | None = number_field()


class CryptoApiBidAsk(Model):
    """The best bid and ask of one pair, with Robinhood's spreads, as the official API reads it.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        symbol: The pair's symbol, as text, such as ``"BTC-USD"``.
        price: The mid price, a ``Decimal``.
        bid_inclusive_of_sell_spread: The bid price, the sell spread included, a
            ``Decimal``.
        sell_spread: The sell spread, a ``Decimal``.
        ask_inclusive_of_buy_spread: The ask price, the buy spread included, a ``Decimal``.
        buy_spread: The buy spread, a ``Decimal``.
        timestamp: When the prices were taken, a timezone-aware timestamp.
    """

    symbol: str | None = text_field()
    price: Decimal | None = number_field()
    bid_inclusive_of_sell_spread: Decimal | None = number_field()
    sell_spread: Decimal | None = number_field()
    ask_inclusive_of_buy_spread: Decimal | None = number_field()
    buy_spread: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()


class CryptoApiEstimatedPrice(Model):
    """The estimated price of a quantity of one pair on one side, as the official API reads it.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        symbol: The pair's symbol, as text, such as ``"BTC-USD"``.
        side: The side of the book, as text: ``"bid"`` or ``"ask"``.
        price: The estimated price, a ``Decimal``.
        quantity: The quantity the price is for, a ``Decimal``.
        bid_inclusive_of_sell_spread: The bid price, the sell spread included, a
            ``Decimal``.
        sell_spread: The sell spread, a ``Decimal``.
        ask_inclusive_of_buy_spread: The ask price, the buy spread included, a ``Decimal``.
        buy_spread: The buy spread, a ``Decimal``.
        timestamp: When the price was estimated, a timezone-aware timestamp.
    """

    symbol: str | None = text_field()
    side: str | None = text_field()
    price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    bid_inclusive_of_sell_spread: Decimal | None = number_field()
    sell_spread: Decimal | None = number_field()
    ask_inclusive_of_buy_spread: Decimal | None = number_field()
    buy_spread: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()
