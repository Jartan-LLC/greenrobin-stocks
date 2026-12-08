"""The option order models: an order, its legs and each leg's fills."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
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
        long_strategy_code: Robinhood's ``long_strategy_code`` value, as text.
        short_strategy_code: Robinhood's ``short_strategy_code`` value, as text.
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
    long_strategy_code: str | None = text_field()
    short_strategy_code: str | None = text_field()


class OptionOrder(Model):
    """An option order, as Robinhood records it: placed, open, filled or cancelled.

    Every field may be ``None`` when Robinhood leaves it out, and every other key Robinhood
    sends is in ``.raw``. These fields came back ``null`` or empty in every live read, so they
    stay in ``.raw``: ``agent_display_name``, ``agent_id``, ``approval_id``,
    ``canceled_agent_id``, ``canceled_agent_name``, ``client_time_at_submission``,
    ``response_category`` and ``sales_taxes``. The Limitations page's "Response fields"
    section says which reads those were.

    Attributes:
        id: The order's id.
        ref_id: The reference id the placing client chose; not always a UUID.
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
        account_number_rhs: Robinhood's ``account_number_rhs`` value, as text.
        average_net_premium_paid: Robinhood's ``average_net_premium_paid`` value, an exact
            ``Decimal``.
        client_ask_at_submission: Robinhood's ``client_ask_at_submission`` value, an exact
            ``Decimal``.
        client_bid_at_submission: Robinhood's ``client_bid_at_submission`` value, an exact
            ``Decimal``.
        contract_fees: Robinhood's ``contract_fees`` value, an exact ``Decimal``.
        derived_state: Robinhood's ``derived_state`` value, as text.
        estimated_total_net_amount: Robinhood's ``estimated_total_net_amount`` value, an exact
            ``Decimal``.
        estimated_total_net_amount_direction: Robinhood's ``estimated_total_net_amount_direction``
            value, as text.
        form_source: Robinhood's ``form_source`` value, as text.
        gold_savings: Robinhood's ``gold_savings`` value, an exact ``Decimal``.
        is_replaceable: Robinhood's ``is_replaceable`` value, a boolean.
        market_hours: Robinhood's ``market_hours`` value, as text.
        placed_agent: Robinhood's ``placed_agent`` value, as text.
        pro_trader_fees: Robinhood's ``pro_trader_fees`` value, an exact ``Decimal``.
        strategy: Robinhood's ``strategy`` value, as text.
        trade_value_multiplier: Robinhood's ``trade_value_multiplier`` value, an exact ``Decimal``.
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
    account_number_rhs: str | None = text_field()
    average_net_premium_paid: Decimal | None = number_field()
    client_ask_at_submission: Decimal | None = number_field()
    client_bid_at_submission: Decimal | None = number_field()
    contract_fees: Decimal | None = number_field()
    derived_state: str | None = text_field()
    estimated_total_net_amount: Decimal | None = number_field()
    estimated_total_net_amount_direction: str | None = text_field()
    form_source: str | None = text_field()
    gold_savings: Decimal | None = number_field()
    is_replaceable: bool | None = boolean_field()
    market_hours: str | None = text_field()
    placed_agent: str | None = text_field()
    pro_trader_fees: Decimal | None = number_field()
    strategy: str | None = text_field()
    trade_value_multiplier: Decimal | None = number_field()
