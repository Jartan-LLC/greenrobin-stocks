"""The option position and price-history models: positions, strategies, their legs and bars."""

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


class OptionPosition(Model):
    """One option contract position in an account, with exact quantities and prices.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the entry as received.

    Attributes:
        id: The position's id, as text.
        option_id: The id of the option the position holds, as text.
        chain_id: The id of the option's chain, as text.
        account: The URL of the account the position is in.
        account_number: The number of the account the position is in, as text.
        account_number_rhs: The account number Robinhood also sends, as text.
        option: The URL of the option the position holds.
        url: The position's URL.
        chain_symbol: The option chain's symbol, as text.
        type: The position's side, as text, such as ``"long"`` or ``"short"``.
        clearing_direction: The cleared position's direction, as text.
        clearing_intraday_direction: The direction of today's cleared change, as text.
        average_price: The average price paid, an exact ``Decimal``.
        quantity: The number of contracts held, an exact ``Decimal``.
        intraday_quantity: The contracts traded today, an exact ``Decimal``.
        intraday_average_open_price: Today's average opening price, an exact ``Decimal``.
        trade_value_multiplier: The contract multiplier, an exact ``Decimal``.
        pending_assignment_quantity: Contracts pending assignment, an exact ``Decimal``.
        pending_buy_quantity: Contracts pending a buy, an exact ``Decimal``.
        pending_exercise_quantity: Contracts pending exercise, an exact ``Decimal``.
        pending_expiration_quantity: Contracts pending expiration, an exact ``Decimal``.
        pending_expired_quantity: Contracts pending removal as expired, an exact
            ``Decimal``.
        pending_sell_quantity: Contracts pending a sell, an exact ``Decimal``.
        clearing_running_quantity: The cleared quantity, an exact ``Decimal``.
        clearing_cost_basis: The cleared cost basis, an exact ``Decimal``.
        clearing_intraday_running_quantity: Today's cleared quantity change, an exact
            ``Decimal``.
        clearing_intraday_cost_basis: Today's cleared cost basis change, an exact
            ``Decimal``.
        expiration_date: The option's expiration date.
        created_at: When the position was created, a timezone-aware timestamp.
        updated_at: When the position last changed, a timezone-aware timestamp.
        opened_at: When the position was opened, a timezone-aware timestamp.
        last_acquired_at: When contracts were last added, a timezone-aware timestamp.
    """

    id: str | None = id_field()
    option_id: str | None = id_field()
    chain_id: str | None = id_field()
    account: str | None = text_field()
    account_number: str | None = text_field()
    account_number_rhs: str | None = text_field()
    option: str | None = text_field()
    url: str | None = text_field()
    chain_symbol: str | None = text_field()
    type: str | None = text_field()
    clearing_direction: str | None = text_field()
    clearing_intraday_direction: str | None = text_field()
    average_price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    intraday_quantity: Decimal | None = number_field()
    intraday_average_open_price: Decimal | None = number_field()
    trade_value_multiplier: Decimal | None = number_field()
    pending_assignment_quantity: Decimal | None = number_field()
    pending_buy_quantity: Decimal | None = number_field()
    pending_exercise_quantity: Decimal | None = number_field()
    pending_expiration_quantity: Decimal | None = number_field()
    pending_expired_quantity: Decimal | None = number_field()
    pending_sell_quantity: Decimal | None = number_field()
    clearing_running_quantity: Decimal | None = number_field()
    clearing_cost_basis: Decimal | None = number_field()
    clearing_intraday_running_quantity: Decimal | None = number_field()
    clearing_intraday_cost_basis: Decimal | None = number_field()
    expiration_date: datetime.date | None = date_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    opened_at: datetime.datetime | None = timestamp_field()
    last_acquired_at: datetime.datetime | None = timestamp_field()


class OptionAggregatePositionLeg(Model):
    """One leg of an option strategy: the contract and how many of it one strategy holds.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the leg as received.

    Attributes:
        id: The leg's id, as text.
        option_id: The id of the leg's option, as text.
        position: The URL of the leg's option position.
        position_type: The leg's side, as text, such as ``"long"`` or ``"short"``.
        option: The URL of the leg's option.
        option_type: ``"call"`` or ``"put"``, as text.
        clearing_direction: The cleared leg's direction, as text.
        expiration_date: The option's expiration date.
        strike_price: The option's strike, an exact ``Decimal``.
        clearing_cost_basis_in_strategy: The leg's cleared cost basis in the strategy, an
            exact ``Decimal``.
        settle_on_open: Whether the option settles on the open, a boolean.
        ratio_quantity: The contracts of this leg in one strategy, an ``int``.
    """

    id: str | None = id_field()
    option_id: str | None = id_field()
    position: str | None = text_field()
    position_type: str | None = text_field()
    option: str | None = text_field()
    option_type: str | None = text_field()
    clearing_direction: str | None = text_field()
    expiration_date: datetime.date | None = date_field()
    strike_price: Decimal | None = number_field()
    clearing_cost_basis_in_strategy: Decimal | None = number_field()
    settle_on_open: bool | None = boolean_field()
    ratio_quantity: int | None = count_field()


class OptionAggregatePosition(Model):
    """One option strategy in an account, its legs grouped, with exact quantities and prices.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the entry as received.

    Attributes:
        id: The strategy's id, as text.
        chain: The URL of the strategy's option chain.
        account: The URL of the account the strategy is in.
        account_number: The number of the account the strategy is in, as text.
        account_number_rhs: The account number Robinhood also sends, as text.
        symbol: The underlying symbol, as text.
        strategy: The strategy's kind, as text, such as ``"long_call"``.
        strategy_code: Robinhood's code for the strategy, as text.
        direction: The strategy's direction, as text, such as ``"debit"``.
        intraday_direction: The direction of today's change, as text.
        clearing_direction: The cleared strategy's direction, as text.
        clearing_intraday_direction: The direction of today's cleared change, as text.
        underlying_type: The underlying's kind, as text, such as ``"equity"``.
        detail_display_name: The name Robinhood shows for the strategy, as text.
        average_open_price: The average opening price, an exact ``Decimal``.
        quantity: The number of strategies held, an exact ``Decimal``.
        intraday_average_open_price: Today's average opening price, an exact ``Decimal``.
        intraday_quantity: The strategies traded today, an exact ``Decimal``.
        trade_value_multiplier: The contract multiplier, an exact ``Decimal``.
        clearing_running_quantity: The cleared quantity, an exact ``Decimal``.
        clearing_cost_basis: The cleared cost basis, an exact ``Decimal``.
        clearing_intraday_running_quantity: Today's cleared quantity change, an exact
            ``Decimal``.
        clearing_intraday_cost_basis: Today's cleared cost basis change, an exact
            ``Decimal``.
        created_at: When the strategy was created, a timezone-aware timestamp.
        updated_at: When the strategy last changed, a timezone-aware timestamp.
        legs: The strategy's legs, each with its own ``.raw``.
    """

    id: str | None = id_field()
    chain: str | None = text_field()
    account: str | None = text_field()
    account_number: str | None = text_field()
    account_number_rhs: str | None = text_field()
    symbol: str | None = text_field()
    strategy: str | None = text_field()
    strategy_code: str | None = text_field()
    direction: str | None = text_field()
    intraday_direction: str | None = text_field()
    clearing_direction: str | None = text_field()
    clearing_intraday_direction: str | None = text_field()
    underlying_type: str | None = text_field()
    detail_display_name: str | None = text_field()
    average_open_price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    intraday_average_open_price: Decimal | None = number_field()
    intraday_quantity: Decimal | None = number_field()
    trade_value_multiplier: Decimal | None = number_field()
    clearing_running_quantity: Decimal | None = number_field()
    clearing_cost_basis: Decimal | None = number_field()
    clearing_intraday_running_quantity: Decimal | None = number_field()
    clearing_intraday_cost_basis: Decimal | None = number_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    legs: list[OptionAggregatePositionLeg] | None = model_list_field(OptionAggregatePositionLeg)


class OptionHistoricalBar(Model):
    """One bar of an option's price history. Its ``.raw`` is the data point as received.

    Every field except ``symbol`` is ``None`` when Robinhood leaves it out, sends ``null``
    or sends ``""``. Fields not listed here stay reachable through ``.raw``.

    Attributes:
        begins_at: When the bar begins, a timezone-aware timestamp.
        open_price: The price at the bar's open, an exact ``Decimal``.
        close_price: The price at the bar's close, an exact ``Decimal``.
        high_price: The bar's highest price, an exact ``Decimal``.
        low_price: The bar's lowest price, an exact ``Decimal``.
        volume: The contracts traded in the bar, an ``int``.
        session: The trading session of the bar, as text.
        interpolated: Whether Robinhood filled the bar in, a boolean.
        symbol: The ticker asked, trimmed and upper-cased, such as ``"AAPL"``; it
            comes from the call, not from the data point.
    """

    begins_at: datetime.datetime | None = timestamp_field()
    open_price: Decimal | None = number_field()
    close_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    volume: int | None = count_field()
    session: str | None = text_field()
    interpolated: bool | None = boolean_field()
    symbol: str | None = text_field()


class OptionHistoricalSeries(Model):
    """The history answer as read, private: the method returns its bars.

    Attributes:
        data_points: The answer's bars, each read from one data point.
    """

    data_points: list[OptionHistoricalBar] | None = model_list_field(OptionHistoricalBar)
