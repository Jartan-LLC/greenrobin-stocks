"""The account listing's and the portfolio's response models."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    date_field,
    id_field,
    model_field,
    number_field,
    text_field,
    timestamp_field,
)


class AccountCashBalance(Model):
    """The cash balances of a cash account: an ``Account``'s ``cash_balances``.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. These
    fields came back ``null`` in every live read, so they stay in ``.raw``:
    ``marked_pattern_day_trader_date`` and ``pattern_day_trader_expiry_date``. The
    Limitations page's "Response fields" section says which reads those were.

    Attributes:
        backup_withholding_total: Cash withheld for backup tax withholding.
        buying_power: Cash available to buy with.
        cash: The cash balance.
        cash_available_for_withdrawal: Cash that can be withdrawn.
        cash_held_for_crypto_orders: Cash held for open crypto orders.
        cash_held_for_dividends: Cash held for dividends.
        cash_held_for_nummus_restrictions: Cash held for crypto restrictions.
        cash_held_for_options_collateral: Cash held as collateral for options.
        cash_held_for_orders: Cash held for open orders.
        cash_held_for_restrictions: Cash held for other restrictions.
        cash_pending_from_options_events: Cash pending from option exercises and
            assignments.
        crypto_buying_power: Cash available to buy crypto with.
        eligible_deposit_as_instant: The deposit amount eligible as instant.
        funding_hold_balance: Cash held for funding.
        instant_allocated: The instant deposit amount allocated.
        instant_used: The instant deposit amount used.
        net_moving_cash: Net cash moving in or out.
        outstanding_interest: Interest owed.
        pending_deposit: Deposits not yet received.
        portfolio_cash: The cash counted in the portfolio.
        settled_amount_borrowed: The settled amount borrowed.
        uncleared_deposits: Deposits not yet cleared.
        uncleared_nummus_deposits: Crypto deposits not yet cleared.
        unsettled_debit: Debits not yet settled.
        unsettled_funds: Funds not yet settled.
        created_at: When the balances were created.
        updated_at: When the balances last changed.
        is_primary_account: Whether this is the login's primary account.
        is_pdt_forever: Whether the account is marked a pattern day trader for good.
    """

    backup_withholding_total: Decimal | None = number_field()
    buying_power: Decimal | None = number_field()
    cash: Decimal | None = number_field()
    cash_available_for_withdrawal: Decimal | None = number_field()
    cash_held_for_crypto_orders: Decimal | None = number_field()
    cash_held_for_dividends: Decimal | None = number_field()
    cash_held_for_nummus_restrictions: Decimal | None = number_field()
    cash_held_for_options_collateral: Decimal | None = number_field()
    cash_held_for_orders: Decimal | None = number_field()
    cash_held_for_restrictions: Decimal | None = number_field()
    cash_pending_from_options_events: Decimal | None = number_field()
    crypto_buying_power: Decimal | None = number_field()
    eligible_deposit_as_instant: Decimal | None = number_field()
    funding_hold_balance: Decimal | None = number_field()
    instant_allocated: Decimal | None = number_field()
    instant_used: Decimal | None = number_field()
    net_moving_cash: Decimal | None = number_field()
    outstanding_interest: Decimal | None = number_field()
    pending_deposit: Decimal | None = number_field()
    portfolio_cash: Decimal | None = number_field()
    settled_amount_borrowed: Decimal | None = number_field()
    uncleared_deposits: Decimal | None = number_field()
    uncleared_nummus_deposits: Decimal | None = number_field()
    unsettled_debit: Decimal | None = number_field()
    unsettled_funds: Decimal | None = number_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    is_primary_account: bool | None = boolean_field()
    is_pdt_forever: bool | None = boolean_field()


class AccountMarginBalance(Model):
    """The margin balances of a margin account: an ``Account``'s ``margin_balances``.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. These
    fields came back ``null`` in every live read, so they stay in ``.raw``:
    ``margin_withdrawal_limit``, ``marked_pattern_day_trader_date`` and
    ``pattern_day_trader_expiry_date``. The Limitations page's "Response fields" section says
    which reads those were.

    Attributes:
        cash: The cash balance.
        cash_available_for_withdrawal: Cash that can be withdrawn.
        cash_held_for_crypto_orders: Cash held for open crypto orders.
        cash_held_for_dividends: Cash held for dividends.
        cash_held_for_nummus_restrictions: Cash held for crypto restrictions.
        cash_held_for_options_collateral: Cash held as collateral for options.
        cash_held_for_orders: Cash held for open orders.
        cash_held_for_restrictions: Cash held for other restrictions.
        cash_pending_from_options_events: Cash pending from option exercises and assignments.
        created_at: When the balances were created.
        crypto_buying_power: Cash available to buy crypto with.
        eligible_deposit_as_instant: The deposit amount eligible as instant.
        funding_hold_balance: Cash held for funding.
        instant_allocated: The instant deposit amount allocated.
        instant_used: The instant deposit amount used.
        is_pdt_forever: Whether the account is marked a pattern day trader for good.
        is_primary_account: Whether this is the login's primary account.
        net_moving_cash: Net cash moving in or out.
        outstanding_interest: Interest owed.
        pending_deposit: Deposits not yet received.
        portfolio_cash: The cash counted in the portfolio.
        settled_amount_borrowed: The settled amount borrowed.
        sma: The special memorandum account balance of a margin account.
        uncleared_deposits: Deposits not yet cleared.
        uncleared_nummus_deposits: Crypto deposits not yet cleared.
        unsettled_debit: Debits not yet settled.
        unsettled_funds: Funds not yet settled.
        updated_at: When the balances last changed.
    """

    cash: Decimal | None = number_field()
    cash_available_for_withdrawal: Decimal | None = number_field()
    cash_held_for_crypto_orders: Decimal | None = number_field()
    cash_held_for_dividends: Decimal | None = number_field()
    cash_held_for_nummus_restrictions: Decimal | None = number_field()
    cash_held_for_options_collateral: Decimal | None = number_field()
    cash_held_for_orders: Decimal | None = number_field()
    cash_held_for_restrictions: Decimal | None = number_field()
    cash_pending_from_options_events: Decimal | None = number_field()
    created_at: datetime.datetime | None = timestamp_field()
    crypto_buying_power: Decimal | None = number_field()
    eligible_deposit_as_instant: Decimal | None = number_field()
    funding_hold_balance: Decimal | None = number_field()
    instant_allocated: Decimal | None = number_field()
    instant_used: Decimal | None = number_field()
    is_pdt_forever: bool | None = boolean_field()
    is_primary_account: bool | None = boolean_field()
    net_moving_cash: Decimal | None = number_field()
    outstanding_interest: Decimal | None = number_field()
    pending_deposit: Decimal | None = number_field()
    portfolio_cash: Decimal | None = number_field()
    settled_amount_borrowed: Decimal | None = number_field()
    sma: Decimal | None = number_field()
    uncleared_deposits: Decimal | None = number_field()
    uncleared_nummus_deposits: Decimal | None = number_field()
    unsettled_debit: Decimal | None = number_field()
    unsettled_funds: Decimal | None = number_field()
    updated_at: datetime.datetime | None = timestamp_field()


# The brokerage_account_type values Robinhood lists a traditional and a Roth IRA with.
_IRA_BROKERAGE_ACCOUNT_TYPES = frozenset({"ira_traditional", "ira_roth"})


class Account(Model):
    """One brokerage account of the login, as Robinhood's account listing gives it.

    ``is_ira`` says whether the account is an IRA. It declares the fields below; every other
    key, such as ``rhs_account_number``, is in ``.raw``. Every field may be ``None`` when
    Robinhood leaves it out, sends it null or sends an empty string. These fields came back
    ``null`` in every live read, so they stay in ``.raw``: ``advisory_account_variant``,
    ``cash_available_trading_only_expiry_date``, ``group_id``, ``group_tax_type``,
    ``group_type``, ``ipo_access_restricted_reason``, ``is_pending_ownership_transition``,
    ``sbloc_enabled_at`` and ``user_option_level``. The Limitations page's "Response fields"
    section says which reads those were.

    Attributes:
        url: The account's URL, which orders send as their account.
        account_number: The account's number.
        user: The URL of the account's user.
        type: The account's kind, such as ``"cash"`` or ``"margin"``.
        brokerage_account_type: The account's brokerage type, such as ``"ira_roth"``.
        state: The account's state, such as ``"active"``.
        option_level: The option trading level granted.
        effective_option_level: The option trading level in effect.
        can_downgrade_to_cash: The URL to downgrade the account to a cash account.
        management_type: How the account is managed.
        user_id: The id of the account's user.
        active_subscription_id: The id of the account's active subscription.
        portfolio_cash: The cash counted in the portfolio.
        buying_power: Cash available to buy with.
        onbp: The overnight buying power.
        cash: The cash balance.
        cash_available_for_withdrawal: Cash that can be withdrawn.
        cash_available_for_withdrawal_without_margin: Cash that can be withdrawn without
            borrowing on margin.
        cash_held_for_orders: Cash held for open orders.
        cash_held_for_options_collateral: Cash held as collateral for options.
        uncleared_deposits: Deposits not yet cleared.
        unsettled_funds: Funds not yet settled.
        unsettled_debit: Debits not yet settled.
        sma: The special memorandum account balance of a margin account.
        sma_held_for_orders: The special memorandum account balance held for orders.
        crypto_buying_power: Cash available to buy crypto with.
        max_ach_early_access_amount: The most a bank deposit makes available early.
        amount_eligible_for_deposit_cancellation: The deposit amount that can be cancelled.
        is_default: Whether Robinhood marks this account as the login's default.
        deactivated: Whether the account is deactivated.
        permanently_deactivated: Whether the account is deactivated for good.
        locked: Whether the account is locked.
        deposit_halted: Whether deposits are halted.
        withdrawal_halted: Whether withdrawals are halted.
        only_position_closing_trades: Whether only trades closing a position are allowed.
        sweep_enabled: Whether cash sweep is on.
        is_pinnacle_account: Whether the account is a Pinnacle account.
        received_ach_debit_locked: Whether a bank debit locked the account.
        drip_enabled: Whether dividend reinvestment is on.
        eligible_for_fractionals: Whether fractional shares can be traded.
        eligible_for_drip: Whether dividend reinvestment can be turned on.
        eligible_for_cash_management: Whether cash management can be turned on.
        cash_management_enabled: Whether cash management is on.
        option_trading_on_expiration_enabled: Whether options can be traded on their
            expiration day.
        fractional_position_closing_only: Whether fractional trades may only close a
            position.
        created_at: When the account was opened.
        updated_at: When the account last changed.
        cash_balances: The balances of a cash account.
        margin_balances: The balances of a margin account.
        affiliate: Robinhood's ``affiliate`` value, as text.
        agentic_allowed: Robinhood's ``agentic_allowed`` value, a boolean.
        agentic_audience: Robinhood's ``agentic_audience`` value, as text.
        car_valid_until: Robinhood's ``car_valid_until`` value, a timezone-aware timestamp.
        cash_available_trading_only: Robinhood's ``cash_available_trading_only`` value, a boolean.
        disable_adt: Robinhood's ``disable_adt`` value, a boolean.
        dynamic_instant_limit: Robinhood's ``dynamic_instant_limit`` value, an exact ``Decimal``.
        equity_trading_lock: Robinhood's ``equity_trading_lock`` value, as text.
        has_futures_account: Robinhood's ``has_futures_account`` value, a boolean.
        ipo_access_restricted: Robinhood's ``ipo_access_restricted`` value, a boolean.
        is_cboe_pro_trader: Robinhood's ``is_cboe_pro_trader`` value, a boolean.
        is_limited_margin: Robinhood's ``is_limited_margin`` value, a boolean.
        is_original: Robinhood's ``is_original`` value, a boolean.
        nickname: Robinhood's ``nickname`` value, as text.
        option_trading_lock: Robinhood's ``option_trading_lock`` value, as text.
        ref_id: Robinhood's ``ref_id`` value, as text.
        sbloc_enabled: Robinhood's ``sbloc_enabled`` value, a boolean.
        second_trade_suitability_completed: Robinhood's ``second_trade_suitability_completed``
            value, a boolean.
        sweep_enrolled: Robinhood's ``sweep_enrolled`` value, a boolean.
        user_dynamic_instant_limit: Robinhood's ``user_dynamic_instant_limit`` value, an exact
            ``Decimal``.
        user_real_instant_limit: Robinhood's ``user_real_instant_limit`` value, an exact
            ``Decimal``.
    """

    url: str | None = text_field()
    account_number: str | None = text_field()
    user: str | None = text_field()
    type: str | None = text_field()
    brokerage_account_type: str | None = text_field()
    state: str | None = text_field()
    option_level: str | None = text_field()
    effective_option_level: str | None = text_field()
    can_downgrade_to_cash: str | None = text_field()
    management_type: str | None = text_field()
    user_id: str | None = id_field()
    active_subscription_id: str | None = id_field()
    portfolio_cash: Decimal | None = number_field()
    buying_power: Decimal | None = number_field()
    onbp: Decimal | None = number_field()
    cash: Decimal | None = number_field()
    cash_available_for_withdrawal: Decimal | None = number_field()
    cash_available_for_withdrawal_without_margin: Decimal | None = number_field()
    cash_held_for_orders: Decimal | None = number_field()
    cash_held_for_options_collateral: Decimal | None = number_field()
    uncleared_deposits: Decimal | None = number_field()
    unsettled_funds: Decimal | None = number_field()
    unsettled_debit: Decimal | None = number_field()
    sma: Decimal | None = number_field()
    sma_held_for_orders: Decimal | None = number_field()
    crypto_buying_power: Decimal | None = number_field()
    max_ach_early_access_amount: Decimal | None = number_field()
    amount_eligible_for_deposit_cancellation: Decimal | None = number_field()
    is_default: bool | None = boolean_field()
    deactivated: bool | None = boolean_field()
    permanently_deactivated: bool | None = boolean_field()
    locked: bool | None = boolean_field()
    deposit_halted: bool | None = boolean_field()
    withdrawal_halted: bool | None = boolean_field()
    only_position_closing_trades: bool | None = boolean_field()
    sweep_enabled: bool | None = boolean_field()
    is_pinnacle_account: bool | None = boolean_field()
    received_ach_debit_locked: bool | None = boolean_field()
    drip_enabled: bool | None = boolean_field()
    eligible_for_fractionals: bool | None = boolean_field()
    eligible_for_drip: bool | None = boolean_field()
    eligible_for_cash_management: bool | None = boolean_field()
    cash_management_enabled: bool | None = boolean_field()
    option_trading_on_expiration_enabled: bool | None = boolean_field()
    fractional_position_closing_only: bool | None = boolean_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    cash_balances: AccountCashBalance | None = model_field(AccountCashBalance)
    margin_balances: AccountMarginBalance | None = model_field(AccountMarginBalance)
    affiliate: str | None = text_field()
    agentic_allowed: bool | None = boolean_field()
    agentic_audience: str | None = text_field()
    car_valid_until: datetime.datetime | None = timestamp_field()
    cash_available_trading_only: bool | None = boolean_field()
    disable_adt: bool | None = boolean_field()
    dynamic_instant_limit: Decimal | None = number_field()
    equity_trading_lock: str | None = text_field()
    has_futures_account: bool | None = boolean_field()
    ipo_access_restricted: bool | None = boolean_field()
    is_cboe_pro_trader: bool | None = boolean_field()
    is_limited_margin: bool | None = boolean_field()
    is_original: bool | None = boolean_field()
    nickname: str | None = text_field()
    option_trading_lock: str | None = text_field()
    ref_id: str | None = text_field()
    sbloc_enabled: bool | None = boolean_field()
    second_trade_suitability_completed: bool | None = boolean_field()
    sweep_enrolled: bool | None = boolean_field()
    user_dynamic_instant_limit: Decimal | None = number_field()
    user_real_instant_limit: Decimal | None = number_field()

    @property
    def is_ira(self) -> bool | None:
        """Whether the account is an IRA, read from ``brokerage_account_type`` alone.

        ``True`` when ``brokerage_account_type`` is ``"ira_traditional"`` or ``"ira_roth"``, the
        values the library knows as IRAs, matched exactly. ``False`` for any other value.
        ``None`` when Robinhood sends no type: the field is absent, null or empty.
        """
        account_type = self.brokerage_account_type
        if account_type is None:
            return None
        return account_type in _IRA_BROKERAGE_ACCOUNT_TYPES


class Portfolio(Model):
    """The portfolio profile of one account: its equity, market value and margin figures.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        url: The portfolio's URL.
        account: The URL of the account it belongs to.
        start_date: The day the portfolio started.
        market_value: The market value of the positions.
        equity: The account's equity.
        extended_hours_market_value: The market value in extended hours.
        extended_hours_equity: The equity in extended hours.
        extended_hours_portfolio_equity: The portfolio equity in extended hours.
        last_core_market_value: The market value at the last regular session's close.
        last_core_equity: The equity at the last regular session's close.
        last_core_portfolio_equity: The portfolio equity at the last regular session's
            close.
        excess_margin: The margin above the requirement.
        excess_maintenance: The equity above the maintenance requirement.
        excess_margin_with_uncleared_deposits: The excess margin, counting uncleared
            deposits.
        excess_maintenance_with_uncleared_deposits: The excess maintenance, counting
            uncleared deposits.
        intraday_excess_maintenance: The excess maintenance during the day.
        equity_previous_close: The equity at the previous close.
        portfolio_equity_previous_close: The portfolio equity at the previous close.
        adjusted_equity_previous_close: The adjusted equity at the previous close.
        adjusted_portfolio_equity_previous_close: The adjusted portfolio equity at the
            previous close.
        withdrawable_amount: The amount that can be withdrawn.
        unwithdrawable_deposits: Deposits that can't be withdrawn yet.
        unwithdrawable_grants: Grants that can't be withdrawn.
        non_usd_currency_equity: The equity held in currencies other than US dollars.
        is_primary_account: Whether the portfolio is the login's primary account's.
        display_currency: Robinhood's ``display_currency`` value, as text.
        last_core_market_value_absolute: Robinhood's ``last_core_market_value_absolute`` value, an
            exact ``Decimal``.
    """

    url: str | None = text_field()
    account: str | None = text_field()
    start_date: datetime.date | None = date_field()
    market_value: Decimal | None = number_field()
    equity: Decimal | None = number_field()
    extended_hours_market_value: Decimal | None = number_field()
    extended_hours_equity: Decimal | None = number_field()
    extended_hours_portfolio_equity: Decimal | None = number_field()
    last_core_market_value: Decimal | None = number_field()
    last_core_equity: Decimal | None = number_field()
    last_core_portfolio_equity: Decimal | None = number_field()
    excess_margin: Decimal | None = number_field()
    excess_maintenance: Decimal | None = number_field()
    excess_margin_with_uncleared_deposits: Decimal | None = number_field()
    excess_maintenance_with_uncleared_deposits: Decimal | None = number_field()
    intraday_excess_maintenance: Decimal | None = number_field()
    equity_previous_close: Decimal | None = number_field()
    portfolio_equity_previous_close: Decimal | None = number_field()
    adjusted_equity_previous_close: Decimal | None = number_field()
    adjusted_portfolio_equity_previous_close: Decimal | None = number_field()
    withdrawable_amount: Decimal | None = number_field()
    unwithdrawable_deposits: Decimal | None = number_field()
    unwithdrawable_grants: Decimal | None = number_field()
    non_usd_currency_equity: Decimal | None = number_field()
    is_primary_account: bool | None = boolean_field()
    display_currency: str | None = text_field()
    last_core_market_value_absolute: Decimal | None = number_field()
