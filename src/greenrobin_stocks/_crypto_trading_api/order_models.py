"""The official Crypto Trading API's order models: the v1 order, field for field.

Each model keeps the field names Robinhood's v1 order uses. Numbers read as ``Decimal``:
exactly when Robinhood sends a string, and through a float when it sends a JSON number, so
rounded past about 15 significant digits. A side, a type or a state reads as the text
Robinhood sent, since an order in a state this library doesn't know still counts as open.
Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``, and
``.raw`` holds the answer as received.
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
    """One fill of an official-API crypto order.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        effective_price: The price the fill traded at, a ``Decimal``.
        quantity: The quantity filled, a ``Decimal``.
        timestamp: When it filled, a timezone-aware timestamp.
    """

    effective_price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()


class CryptoApiOrderConfig(Model):
    """The settings of an official-API crypto order's kind, as its configuration gives them.

    The order holds one configuration, under its kind's name; each kind gives only the
    fields it takes.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        asset_quantity: The quantity of the asset, a ``Decimal``.
        quote_amount: The amount in the quote currency, such as dollars, a ``Decimal``.
        limit_price: The limit price, a ``Decimal``.
        stop_price: The stop price, a ``Decimal``.
        time_in_force: How long the order stays open, as text, such as ``"gtc"``.
    """

    asset_quantity: Decimal | None = number_field()
    quote_amount: Decimal | None = number_field()
    limit_price: Decimal | None = number_field()
    stop_price: Decimal | None = number_field()
    time_in_force: str | None = text_field()


class CryptoApiOrder(Model):
    """One crypto order placed through the official Crypto Trading API.

    A number Robinhood sends as a string reads exactly; one it sends as a JSON number is
    read through a float, so a value with more than about 15 significant digits is rounded.

    Attributes:
        id: The order's id, as text.
        account_number: The crypto account's number, as text.
        symbol: The pair's symbol, as text, such as ``"BTC-USD"``.
        client_order_id: The client order id the order was placed with, as text.
        side: ``"buy"`` or ``"sell"``, as text.
        type: The order's kind, as text, such as ``"limit"``.
        state: The order's state, as text, such as ``"open"`` or ``"filled"``.
        average_price: The average fill price, a ``Decimal``.
        filled_asset_quantity: The quantity filled so far, a ``Decimal``.
        tax_withheld_amount: The tax withheld from a sale, a ``Decimal``.
        estimated_tax_withholding_amount_remaining: The tax still to withhold from a sale,
            a ``Decimal``.
        created_at: When the order was placed, a timezone-aware timestamp.
        updated_at: When the order last changed, a timezone-aware timestamp.
        executions: The order's fills, each a ``CryptoApiOrderExecution``.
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
    tax_withheld_amount: Decimal | None = number_field()
    estimated_tax_withholding_amount_remaining: Decimal | None = number_field()
    created_at: datetime | None = timestamp_field()
    updated_at: datetime | None = timestamp_field()
    executions: list[CryptoApiOrderExecution] | None = model_list_field(CryptoApiOrderExecution)
    market_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    limit_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    stop_loss_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
    stop_limit_order_config: CryptoApiOrderConfig | None = model_field(CryptoApiOrderConfig)
