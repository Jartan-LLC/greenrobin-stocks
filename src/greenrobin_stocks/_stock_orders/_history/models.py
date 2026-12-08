"""The stock order models: an order, its fills and its dollar amounts."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    date_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class StockOrderNotional(Model):
    """A dollar amount Robinhood gives on a stock order, such as its executed notional.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``.

    Attributes:
        amount: The amount.
        currency_code: The currency, such as ``"USD"``.
        currency_id: The currency's id.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()
    currency_id: str | None = id_field()


class StockOrderExecution(Model):
    """One fill of a stock order.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``.

    Attributes:
        id: The fill's id.
        price: The price per share.
        quantity: The shares filled.
        rounded_notional: The fill's dollar amount, as Robinhood rounds it.
        fees: The fill's fees.
        sec_fee: The fill's SEC fee.
        taf_fee: The fill's trading activity fee.
        cat_fee: The fill's consolidated audit trail fee.
        settlement_date: The day the fill settles.
        trade_execution_date: The day the fill was traded.
        timestamp: When the fill happened.
    """

    id: str | None = id_field()
    price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    rounded_notional: Decimal | None = number_field()
    fees: Decimal | None = number_field()
    sec_fee: Decimal | None = number_field()
    taf_fee: Decimal | None = number_field()
    cat_fee: Decimal | None = number_field()
    settlement_date: datetime.date | None = date_field()
    trade_execution_date: datetime.date | None = date_field()
    timestamp: datetime.datetime | None = timestamp_field()


class StockOrder(Model):
    """A stock order, as Robinhood records it: placed, open, filled or cancelled.

    Its instrument, position and account are its fields' ids and URLs; reading an order
    reads none of them. Every field may be ``None`` when Robinhood leaves it out, and every
    other key Robinhood sends, such as ``order_form_type``, is in ``.raw``.

    Attributes:
        id: The order's id.
        ref_id: The reference id the order was placed with.
        instrument_id: The id of the stock's instrument.
        url: The order's URL.
        account: The URL of the account it was placed in.
        instrument: The URL of the stock's instrument.
        cancel: The URL that cancels it, while Robinhood still lets the caller cancel it.
        position: The URL of the position it trades.
        state: Its state, such as ``"filled"``, ``"cancelled"`` or ``"unconfirmed"``.
        derived_state: The state Robinhood shows for it.
        side: ``"buy"`` or ``"sell"``.
        type: ``"market"`` or ``"limit"``.
        time_in_force: How long it stays open, such as ``"gfd"`` or ``"gtc"``.
        trigger: ``"immediate"``, or ``"stop"`` for a stop order.
        market_hours: The session it may fill in, such as ``"regular_hours"``.
        position_effect: Whether it opens or closes a position.
        reject_reason: Why Robinhood rejected it, if it did.
        extended_hours: Whether it may fill outside regular hours.
        quantity: The shares ordered.
        cumulative_quantity: The shares filled so far.
        average_price: The average fill price per share.
        price: The limit price, or the price Robinhood set for a market order.
        stop_price: The stop price.
        preset_percent_limit: The preset limit, as a fraction of the price.
        fees: The order's fees.
        sec_fees: The order's SEC fees.
        taf_fees: The order's trading activity fees.
        cat_fees: The order's consolidated audit trail fees.
        executions: Its fills, in Robinhood's order.
        executed_notional: The dollar amount filled.
        dollar_based_amount: The dollar amount asked, for an order by dollars.
        total_notional: The order's total dollar amount.
        created_at: When it was placed.
        updated_at: When it last changed.
        last_transaction_at: When it last filled or changed state.
    """

    id: str | None = id_field()
    ref_id: str | None = text_field()
    instrument_id: str | None = id_field()
    url: str | None = text_field()
    account: str | None = text_field()
    instrument: str | None = text_field()
    cancel: str | None = text_field()
    position: str | None = text_field()
    state: str | None = text_field()
    derived_state: str | None = text_field()
    side: str | None = text_field()
    type: str | None = text_field()
    time_in_force: str | None = text_field()
    trigger: str | None = text_field()
    market_hours: str | None = text_field()
    position_effect: str | None = text_field()
    reject_reason: str | None = text_field()
    extended_hours: bool | None = boolean_field()
    quantity: Decimal | None = number_field()
    cumulative_quantity: Decimal | None = number_field()
    average_price: Decimal | None = number_field()
    price: Decimal | None = number_field()
    stop_price: Decimal | None = number_field()
    preset_percent_limit: Decimal | None = number_field()
    fees: Decimal | None = number_field()
    sec_fees: Decimal | None = number_field()
    taf_fees: Decimal | None = number_field()
    cat_fees: Decimal | None = number_field()
    executions: list[StockOrderExecution] | None = model_list_field(StockOrderExecution)
    executed_notional: StockOrderNotional | None = model_field(StockOrderNotional)
    dollar_based_amount: StockOrderNotional | None = model_field(StockOrderNotional)
    total_notional: StockOrderNotional | None = model_field(StockOrderNotional)
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    last_transaction_at: datetime.datetime | None = timestamp_field()
