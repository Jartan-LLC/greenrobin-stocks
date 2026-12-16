"""The stock order models: an order, its fills and its dollar amounts."""

import datetime
from decimal import Decimal
from typing import cast

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    date_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._models.money import Money


class StockOrderExecution(Model):
    """One fill of a stock order.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``. These fields came back ``null`` or empty in every live read, so they
    stay in ``.raw``: ``ftt_fee``, ``ftt_fx_fee``, ``ipo_access_execution_rank`` and
    ``sales_taxes``. The Limitations page's "Response fields" section says which accounts were read.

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
    reads none of them. ``account_number`` is the number of the account it is of, read from
    its ``account`` URL. Every field may be ``None`` when Robinhood leaves it out, and every
    other key Robinhood sends is in ``.raw``. These fields came back ``null`` or empty in
    every live read, so they stay in ``.raw``: ``agent_display_name``, ``agent_id``,
    ``approval_id``, ``canceled_agent_id``, ``canceled_agent_name``, ``ftt_fees``,
    ``ftt_fx_fees``, ``investment_schedule_id``, ``ipo_access_lower_collared_price``,
    ``ipo_access_lower_price``, ``ipo_access_requested_quantity``,
    ``ipo_access_upper_collared_price``, ``ipo_access_upper_price``,
    ``last_trail_price_source``, ``parent_advanced_order_contingency_type``,
    ``parent_advanced_order_id``, ``pending_cancel_open_agent``, ``reject_reason``,
    ``replaces``, ``requested_notional_amount``, ``root_advanced_order_contingency_type``,
    ``root_advanced_order_id``, ``sales_taxes`` and ``stop_triggered_at``. The Limitations
    page's "Response fields" section says which accounts were read.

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
        account_number_rhs: Robinhood's ``account_number_rhs`` value, as text.
        has_ipo_access_custom_price_limit: Robinhood's ``has_ipo_access_custom_price_limit`` value,
            a boolean.
        ipo_access_cancellation_reason: Robinhood's ``ipo_access_cancellation_reason`` value, as
            text.
        is_editable: Robinhood's ``is_editable`` value, a boolean.
        is_ipo_access_order: Robinhood's ``is_ipo_access_order`` value, a boolean.
        is_ipo_access_price_finalized: Robinhood's ``is_ipo_access_price_finalized`` value, a
            boolean.
        is_primary_account: Robinhood's ``is_primary_account`` value, a boolean.
        is_visible_to_user: Robinhood's ``is_visible_to_user`` value, a boolean.
        last_update_version: Robinhood's ``last_update_version`` value, a whole number.
        order_form_type: Robinhood's ``order_form_type`` value, as text.
        order_form_version: Robinhood's ``order_form_version`` value, a whole number.
        override_day_trade_checks: Robinhood's ``override_day_trade_checks`` value, a boolean.
        override_dtbp_checks: Robinhood's ``override_dtbp_checks`` value, a boolean.
        placed_agent: Robinhood's ``placed_agent`` value, as text.
        response_category: Robinhood's ``response_category`` value, as text.
        tax_lot_selection_type: Robinhood's ``tax_lot_selection_type`` value, as text.
        user_cancel_request_state: Robinhood's ``user_cancel_request_state`` value, as text.
        user_uuid: Robinhood's ``user_uuid`` value, as text.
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
    executed_notional: Money | None = model_field(Money)
    dollar_based_amount: Money | None = model_field(Money)
    total_notional: Money | None = model_field(Money)
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    last_transaction_at: datetime.datetime | None = timestamp_field()
    account_number_rhs: str | None = text_field()
    has_ipo_access_custom_price_limit: bool | None = boolean_field()
    ipo_access_cancellation_reason: str | None = text_field()
    is_editable: bool | None = boolean_field()
    is_ipo_access_order: bool | None = boolean_field()
    is_ipo_access_price_finalized: bool | None = boolean_field()
    is_primary_account: bool | None = boolean_field()
    is_visible_to_user: bool | None = boolean_field()
    last_update_version: int | None = count_field()
    order_form_type: str | None = text_field()
    order_form_version: int | None = count_field()
    override_day_trade_checks: bool | None = boolean_field()
    override_dtbp_checks: bool | None = boolean_field()
    placed_agent: str | None = text_field()
    response_category: str | None = text_field()
    tax_lot_selection_type: str | None = text_field()
    user_cancel_request_state: str | None = text_field()
    user_uuid: str | None = text_field()

    @property
    def account_number(self) -> str | None:
        """The number of the account the order is of, read from its ``account`` URL.

        On a read of the default account or of the accounts given, the open-order read and
        cancel-all included, it is in the listing's spelling: the read matches the number against
        the account listing, and this is the listed number it matched, as
        ``StockHolding.account_number`` holds it. On a read of one order, or the order a cancel
        or a placement answers with, no listing is matched and it is the number as the URL
        spells it. ``None`` when that URL names no account, and on a model not built by a client
        method.
        """
        return cast("str | None", vars(self).get("_account_number"))
