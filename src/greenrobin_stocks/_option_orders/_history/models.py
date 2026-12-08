"""The option order models: an order, its legs and each leg's fills."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    count_field,
    date_field,
    id_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class OptionOrderExecution(Model):
    """One fill of an option order's leg.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``.

    Attributes:
        id: The fill's id.
        price: The price per contract share.
        quantity: The contracts filled.
        settlement_date: The day the fill settles.
        trade_date: The day the fill was traded.
        timestamp: When the fill happened.
    """

    id: str | None = id_field()
    price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    settlement_date: datetime.date | None = date_field()
    trade_date: datetime.date | None = date_field()
    timestamp: datetime.datetime | None = timestamp_field()


class OptionOrderLeg(Model):
    """One leg of an option order: the contract it trades, read from the order itself.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``.

    Attributes:
        id: The leg's id.
        option: The URL of the leg's option instrument; reading the order never reads it.
        side: ``"buy"`` or ``"sell"``.
        position_effect: ``"open"`` or ``"close"``.
        option_type: ``"call"`` or ``"put"``.
        expiration_date: The contract's expiration date.
        strike_price: The contract's strike price.
        ratio_quantity: The leg's contracts per unit of the order, a whole number.
        executions: The leg's fills, in Robinhood's order.
    """

    id: str | None = id_field()
    option: str | None = text_field()
    side: str | None = text_field()
    position_effect: str | None = text_field()
    option_type: str | None = text_field()
    expiration_date: datetime.date | None = date_field()
    strike_price: Decimal | None = number_field()
    ratio_quantity: int | None = count_field()
    executions: list[OptionOrderExecution] | None = model_list_field(OptionOrderExecution)


class OptionOrder(Model):
    """An option order, as Robinhood records it: placed, open, filled or cancelled.

    Each leg carries its contract's expiry, strike and type, so reading an order reads no
    option instrument. Every field may be ``None`` when Robinhood leaves it out, and every
    other key Robinhood sends, such as ``form_source``, is in ``.raw``.

    Attributes:
        id: The order's id.
        ref_id: The reference id the order was placed with, as text: the client that placed
            it chose it, so it isn't held to the UUID form ``id`` is.
        chain_id: The id of the option chain it trades.
        account_number: The account it was placed in.
        chain_symbol: The chain's underlying symbol.
        state: Its state, such as ``"filled"``, ``"cancelled"`` or ``"queued"``.
        direction: ``"debit"`` or ``"credit"``.
        type: ``"market"`` or ``"limit"``.
        time_in_force: How long it stays open, such as ``"gfd"`` or ``"gtc"``.
        trigger: ``"immediate"``, or ``"stop"`` for a stop order.
        cancel_url: The URL that cancels it, while Robinhood still lets the caller cancel it.
        opening_strategy: The strategy the order opens, such as a vertical spread.
        closing_strategy: The strategy the order closes.
        processed_premium_direction: Whether ``processed_premium`` is paid or received.
        net_amount_direction: Whether ``net_amount`` is paid or received.
        quantity: The order's quantity.
        processed_quantity: The quantity filled so far.
        pending_quantity: The quantity still open.
        canceled_quantity: The quantity cancelled.
        price: The limit price per contract share.
        stop_price: The stop price.
        premium: The premium asked.
        processed_premium: The premium filled so far.
        net_amount: The order's net amount.
        regulatory_fees: The order's regulatory fees.
        created_at: When it was placed.
        updated_at: When it last changed.
        legs: Its legs, in Robinhood's order.
    """

    id: str | None = id_field()
    ref_id: str | None = text_field()
    chain_id: str | None = id_field()
    account_number: str | None = text_field()
    chain_symbol: str | None = text_field()
    state: str | None = text_field()
    direction: str | None = text_field()
    type: str | None = text_field()
    time_in_force: str | None = text_field()
    trigger: str | None = text_field()
    cancel_url: str | None = text_field()
    opening_strategy: str | None = text_field()
    closing_strategy: str | None = text_field()
    processed_premium_direction: str | None = text_field()
    net_amount_direction: str | None = text_field()
    quantity: Decimal | None = number_field()
    processed_quantity: Decimal | None = number_field()
    pending_quantity: Decimal | None = number_field()
    canceled_quantity: Decimal | None = number_field()
    price: Decimal | None = number_field()
    stop_price: Decimal | None = number_field()
    premium: Decimal | None = number_field()
    processed_premium: Decimal | None = number_field()
    net_amount: Decimal | None = number_field()
    regulatory_fees: Decimal | None = number_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    legs: list[OptionOrderLeg] | None = model_list_field(OptionOrderLeg)
