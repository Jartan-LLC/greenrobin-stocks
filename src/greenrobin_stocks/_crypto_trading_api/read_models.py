"""The official Crypto Trading API's read models: the answers, field for field.

A status or a side reads as the text Robinhood sent, since the API may add values.
"""

from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    guaranteed,
    number_field,
    text_field,
    timestamp_field,
)


class CryptoApiAccount(Model):
    """The crypto trading account the API keys belong to, as the official API reads it.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends
    is in ``.raw``. Robinhood's ``is_subject_to_tax_withholding`` and ``tax_withholding_status``
    aren't attributes: read them from ``.raw`` when the answer holds them.

    Attributes:
        account_number: The crypto account's number.
        status: The account's status, such as ``"active"``, ``"deactivated"`` or ``"sell_only"``.
        buying_power: The buying power, in ``buying_power_currency``.
        buying_power_currency: The currency of the buying power, such as ``"USD"``.
    """

    account_number: str | None = text_field()
    status: str | None = text_field()
    buying_power: Decimal | None = number_field()
    buying_power_currency: str | None = text_field()


class CryptoApiTradingPair(Model):
    """One trading pair the official API trades, such as ``"BTC-USD"``, with its increments.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends
    is in ``.raw``.

    Attributes:
        symbol: The pair's symbol, such as ``"BTC-USD"``.
        asset_code: The code of the asset traded, such as ``"BTC"``.
        quote_code: The code of the currency it is priced in, such as ``"USD"``.
        quote_increment: The step an order's price must be a multiple of.
        asset_increment: The step an order's quantity must be a multiple of.
        min_order_size: The smallest quantity per order.
        max_order_size: The largest quantity per order.
        status: Whether the pair can be traded, such as ``"tradable"``, ``"untradable"`` or
            ``"sellonly"``.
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

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends
    is in ``.raw``.

    Attributes:
        account_number: The crypto account's number.
        asset_code: The code of the asset held, such as ``"BTC"``.
        total_quantity: The quantity held.
        quantity_available_for_trading: The quantity that can be sold now.
    """

    account_number: str | None = text_field()
    asset_code: str | None = text_field()
    total_quantity: Decimal | None = number_field()
    quantity_available_for_trading: Decimal | None = number_field()


class CryptoApiBidAsk(Model):
    """The best bid and ask of one pair, with Robinhood's spreads, as the official API reads it.

    Every field but ``symbol``, which the read matches to a symbol it sent, may be ``None`` when
    Robinhood leaves it out, and every other key Robinhood sends is in ``.raw``.

    Attributes:
        symbol: The pair's symbol, such as ``"BTC-USD"``.
        price: The mid price.
        bid_inclusive_of_sell_spread: The bid price, the sell spread included.
        sell_spread: The sell spread.
        ask_inclusive_of_buy_spread: The ask price, the buy spread included.
        buy_spread: The buy spread.
        timestamp: When the prices were taken.
    """

    symbol: str = guaranteed(text_field())
    price: Decimal | None = number_field()
    bid_inclusive_of_sell_spread: Decimal | None = number_field()
    sell_spread: Decimal | None = number_field()
    ask_inclusive_of_buy_spread: Decimal | None = number_field()
    buy_spread: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()


class CryptoApiEstimatedPrice(Model):
    """The estimated price of a quantity of one pair on one side, as the official API reads it.

    Every field but ``symbol``, ``side`` and ``quantity``, which the read checks against the ones it
    sent, may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends is in
    ``.raw``.

    Attributes:
        symbol: The pair's symbol, such as ``"BTC-USD"``.
        side: The side of the book: ``"bid"`` or ``"ask"``.
        price: The estimated price.
        quantity: The quantity the price is for.
        bid_inclusive_of_sell_spread: The bid price, the sell spread included.
        sell_spread: The sell spread.
        ask_inclusive_of_buy_spread: The ask price, the buy spread included.
        buy_spread: The buy spread.
        timestamp: When the price was estimated.
    """

    symbol: str = guaranteed(text_field())
    side: str = guaranteed(text_field())
    price: Decimal | None = number_field()
    quantity: Decimal = guaranteed(number_field())
    bid_inclusive_of_sell_spread: Decimal | None = number_field()
    sell_spread: Decimal | None = number_field()
    ask_inclusive_of_buy_spread: Decimal | None = number_field()
    buy_spread: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()
