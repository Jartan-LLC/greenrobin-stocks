"""The official Crypto Trading API's order models: the order as v1 places it and v2 lists it.

A side, a type or a state reads as the text Robinhood sent, so an order in a state this library
doesn't know still counts as open.
"""

from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class CryptoApiOrderExecution(Model):
    """One fill of a crypto order as the official Crypto Trading API returns it.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends
    is in ``.raw``.

    Attributes:
        effective_price: The price the fill traded at.
        quantity: The quantity filled.
        timestamp: When it filled.
    """

    effective_price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()


class CryptoApiOrderConfig(Model):
    """The settings of a crypto order's kind, as the official Crypto Trading API returns them.

    The order holds one configuration, under its kind's name; each kind gives only the fields it
    takes. Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``.

    Attributes:
        asset_quantity: The quantity of the asset.
        quote_amount: The amount in the quote currency, such as dollars.
        limit_price: The limit price.
        stop_price: The stop price.
        time_in_force: How long the order stays open, such as ``"gtc"``.
    """

    asset_quantity: Decimal | None = number_field()
    quote_amount: Decimal | None = number_field()
    limit_price: Decimal | None = number_field()
    stop_price: Decimal | None = number_field()
    time_in_force: str | None = text_field()


class CryptoApiOrder(Model):
    """One crypto order as the official Crypto Trading API returns it.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood sends
    is in ``.raw``. Robinhood's ``fee_charged``, ``estimated_fee_remaining``,
    ``tax_withheld_amount`` and ``estimated_tax_withholding_amount_remaining`` aren't attributes:
    read them from ``.raw`` when the answer holds them.

    Attributes:
        id: The order's id.
        account_number: The crypto account's number.
        symbol: The pair's symbol, such as ``"BTC-USD"``.
        client_order_id: The client order id the order was placed with.
        side: ``"buy"`` or ``"sell"``.
        type: The order's kind, such as ``"limit"``.
        state: The order's state, such as ``"open"`` or ``"filled"``.
        average_price: The average fill price.
        filled_asset_quantity: The quantity filled so far.
        created_at: When the order was placed.
        updated_at: When the order last changed.
        executions: The order's fills.
        market_order_config: A market order's settings.
        limit_order_config: A limit order's settings.
        stop_loss_order_config: A stop-loss order's settings.
        stop_limit_order_config: A stop-limit order's settings.
    """

    id: str | None = text_field()
    account_number: str | None = text_field()
    symbol: str | None = text_field()
    client_order_id: str | None = text_field()
    side: str | None = text_field()
    type: str | None = text_field()
    state: str | None = text_field()
    average_price: Decimal | None = number_field()
    filled_asset_quantity: Decimal | None = number_field()
    created_at: datetime | None = timestamp_field()
    updated_at: datetime | None = timestamp_field()
    executions: list[CryptoApiOrderExecution] | None = model_list_field(CryptoApiOrderExecution)
    market_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    limit_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    stop_loss_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    stop_limit_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
