"""The option position, event and history models: positions, strategies, legs, events and bars."""

import datetime
from decimal import Decimal
from typing import cast

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    count_field,
    date_field,
    guaranteed,
    id_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class OptionPosition(Model):
    """One option contract position in an account.

    Every field but ``account_number``, which the read checks names an account asked, is
    ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the entry as received.

    Attributes:
        id: The position's id.
        option_id: The id of the option the position holds.
        chain_id: The id of the option's chain.
        account: The URL of the account the position is in.
        account_number: The number of the account the position is in.
        account_number_rhs: The account number Robinhood also sends.
        option: The URL of the option the position holds.
        url: The position's URL.
        chain_symbol: The option chain's symbol.
        type: The position's side, such as ``"long"`` or ``"short"``.
        clearing_direction: The cleared position's direction.
        clearing_intraday_direction: The direction of today's cleared change.
        average_price: The average price paid.
        quantity: The number of contracts held.
        intraday_quantity: The contracts traded today.
        intraday_average_open_price: Today's average opening price.
        trade_value_multiplier: The contract multiplier.
        pending_assignment_quantity: Contracts pending assignment.
        pending_buy_quantity: Contracts pending a buy.
        pending_exercise_quantity: Contracts pending exercise.
        pending_expiration_quantity: Contracts pending expiration.
        pending_expired_quantity: Contracts pending removal as expired.
        pending_sell_quantity: Contracts pending a sell.
        clearing_running_quantity: The cleared quantity.
        clearing_cost_basis: The cleared cost basis.
        clearing_intraday_running_quantity: Today's cleared quantity change.
        clearing_intraday_cost_basis: Today's cleared cost basis change.
        expiration_date: The option's expiration date.
        created_at: When the position was created, timezone-aware.
        updated_at: When the position last changed, timezone-aware.
        opened_at: When the position was opened, timezone-aware.
        last_acquired_at: When contracts were last added, timezone-aware.
    """

    id: str | None = id_field()
    option_id: str | None = id_field()
    chain_id: str | None = id_field()
    account: str | None = text_field()
    account_number: str = guaranteed(text_field())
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
        id: The leg's id.
        option_id: The id of the leg's option.
        position: The URL of the leg's option position.
        position_type: The leg's side, such as ``"long"`` or ``"short"``.
        option: The URL of the leg's option.
        option_type: ``"call"`` or ``"put"``.
        clearing_direction: The cleared leg's direction.
        expiration_date: The option's expiration date.
        strike_price: The option's strike.
        clearing_cost_basis_in_strategy: The leg's cleared cost basis in the strategy.
        settle_on_open: Whether the option settles on the open.
        ratio_quantity: The contracts of this leg in one strategy.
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
    """One option strategy in an account, its legs grouped.

    Every field but ``account_number``, which the read checks names an account asked, is
    ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, the entry as received.

    Attributes:
        id: The strategy's id.
        chain: The URL of the strategy's option chain.
        account: The URL of the account the strategy is in.
        account_number: The number of the account the strategy is in.
        account_number_rhs: The account number Robinhood also sends.
        symbol: The underlying symbol.
        strategy: The strategy's kind, such as ``"long_call"``.
        strategy_code: Robinhood's code for the strategy.
        direction: The strategy's direction, such as ``"debit"``.
        intraday_direction: The direction of today's change.
        clearing_direction: The cleared strategy's direction.
        clearing_intraday_direction: The direction of today's cleared change.
        underlying_type: The underlying's kind, such as ``"equity"``.
        detail_display_name: The name Robinhood shows for the strategy.
        average_open_price: The average opening price.
        quantity: The number of strategies held.
        intraday_average_open_price: Today's average opening price.
        intraday_quantity: The strategies traded today.
        trade_value_multiplier: The contract multiplier.
        clearing_running_quantity: The cleared quantity.
        clearing_cost_basis: The cleared cost basis.
        clearing_intraday_running_quantity: Today's cleared quantity change.
        clearing_intraday_cost_basis: Today's cleared cost basis change.
        created_at: When the strategy was created, timezone-aware.
        updated_at: When the strategy last changed, timezone-aware.
        legs: The strategy's legs, each with its own ``.raw``.
    """

    id: str | None = id_field()
    chain: str | None = text_field()
    account: str | None = text_field()
    account_number: str = guaranteed(text_field())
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
    """One bar of an option's price history.

    Every field except ``symbol`` is ``None`` when Robinhood leaves it out, sends ``null``
    or sends ``""``. Fields not listed here stay reachable through ``.raw``, the data point
    as received.

    Attributes:
        begins_at: When the bar begins, timezone-aware.
        open_price: The price at the bar's open.
        close_price: The price at the bar's close.
        high_price: The bar's highest price.
        low_price: The bar's lowest price.
        volume: The contracts traded in the bar.
        session: The trading session of the bar.
        interpolated: Whether Robinhood filled the bar in.
        symbol: The ticker asked, trimmed and upper-cased, such as ``"AAPL"``; it comes
            from the call, not from the data point.
    """

    begins_at: datetime.datetime | None = timestamp_field()
    open_price: Decimal | None = number_field()
    close_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    volume: int | None = count_field()
    session: str | None = text_field()
    interpolated: bool | None = boolean_field()
    symbol: str = guaranteed(text_field())


class OptionHistoricalSeries(Model):
    """The history answer as read, private: the method returns its bars.

    Attributes:
        data_points: The answer's bars, each read from one data point.
    """

    data_points: list[OptionHistoricalBar] | None = model_list_field(OptionHistoricalBar)


class OptionEvent(Model):
    """An event on an option position of a stock, such as an exercise, assignment or expiry.

    ``account_number`` is the number of the account the position is in, read from its ``account``
    URL. Every field but ``account``, which the read checks is an account URL, is ``None`` when
    Robinhood leaves it out, sends ``null`` or sends ``""``. Fields not listed here stay reachable
    through ``.raw``, among them ``cash_component`` and ``equity_components``, whose shape isn't
    known. Robinhood's ``chain_id``, ``created_at``, ``direction``, ``event_date``, ``id``,
    ``option``, ``position``, ``quantity``, ``state``, ``total_cash_amount``, ``underlying_price``
    and ``updated_at`` aren't attributes: read them from ``.raw`` when the answer holds them.

    Attributes:
        account: The URL of the account the position is in.
        type: The kind of event, as text.
    """

    account: str = guaranteed(text_field())
    type: str | None = text_field()

    @property
    def account_number(self) -> str | None:
        """The number of the account the event is of, read from its ``account`` URL.

        In the listing's spelling: the read matches the number against the account listing,
        and this is the listed number it matched, as ``StockHolding.account_number`` holds it.
        ``None`` on a model not built by a client method.
        """
        return cast("str | None", vars(self).get("_account_number"))
