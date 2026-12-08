"""Contains functions for getting all the information tied to a user account."""

from typing import Any, Literal, overload

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.request import DataType, JSONObject, filter_data, request_get


@overload
def load_account_profile(
    account_number: str | None = None,
    info: None = None,
    data_type: Literal["regular", "indexzero"] = "indexzero",
) -> JSONObject | None: ...
@overload
def load_account_profile(
    account_number: str | None, info: None, data_type: Literal["results", "pagination"]
) -> JSONObject | list[JSONObject] | None: ...
@overload
def load_account_profile(
    account_number: str | None = None,
    info: None = None,
    *,
    data_type: Literal["results", "pagination"],
) -> JSONObject | list[JSONObject] | None: ...
@overload
def load_account_profile(
    account_number: str | None, info: str, data_type: DataType = "indexzero"
) -> Any: ...
@overload
def load_account_profile(
    account_number: str | None = None, *, info: str, data_type: DataType = "indexzero"
) -> Any: ...
@login_required
def load_account_profile(
    account_number: str | None = None, info: str | None = None, data_type: DataType = "indexzero"
) -> Any:
    """Gets the information associated with the account's profile.

    This includes day trading information and the cash held by Robinhood.

    Args:
        account_number: The Robinhood account number. If None, the accounts are listed and
            filtered by ``data_type``.
        info: The name of the key whose value is to be returned from the function.
        data_type: How to filter the list of accounts when ``account_number`` is None.
            'regular' returns the unfiltered data. 'results' returns data['results'].
            'pagination' returns data['results'] and appends the results of every page that
            data['next'] links to. 'indexzero' returns data['results'][0], the first account.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``url``, ``portfolio_cash``, ``can_downgrade_to_cash``, ``user``,
        ``account_number``, ``type``, ``created_at``, ``updated_at``, ``deactivated``,
        ``deposit_halted``, ``only_position_closing_trades``, ``buying_power``,
        ``cash_available_for_withdrawal``, ``cash``, ``cash_held_for_orders``,
        ``uncleared_deposits``, ``sma``, ``sma_held_for_orders``, ``unsettled_funds``,
        ``unsettled_debit``, ``crypto_buying_power``, ``max_ach_early_access_amount``,
        ``cash_balances``, ``margin_balances``, ``sweep_enabled``, ``instant_eligibility``,
        ``option_level``, ``is_pinnacle_account``, ``rhs_account_number``, ``state``,
        ``active_subscription_id``, ``locked``, ``permanently_deactivated``,
        ``received_ach_debit_locked``, ``drip_enabled``, ``eligible_for_fractionals``,
        ``eligible_for_drip``, ``eligible_for_cash_management``, ``cash_management_enabled``,
        ``option_trading_on_expiration_enabled``, ``cash_held_for_options_collateral``,
        ``fractional_position_closing_only``, ``user_id``, ``rhs_stock_loan_consent_status``.
    """
    url = account_profile_url(account_number)
    data = request_get(url) if account_number is not None else request_get(url, data_type)
    return filter_data(data, info)


@overload
def load_basic_profile(info: None = None) -> JSONObject | None: ...
@overload
def load_basic_profile(info: str) -> Any: ...
@login_required
def load_basic_profile(info: str | None = None) -> Any:
    """Gets the information associated with the personal profile.

    This includes the phone number, city, marital status, and date of birth.

    Args:
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``user``, ``address``, ``city``, ``state``, ``zipcode``,
        ``phone_number``, ``marital_status``, ``date_of_birth``, ``citizenship``,
        ``country_of_residence``, ``number_dependents``, ``signup_as_rhs``, ``tax_id_ssn``,
        ``updated_at``.
    """
    url = basic_profile_url()
    data = request_get(url)
    return filter_data(data, info)


@overload
def load_investment_profile(info: None = None) -> JSONObject | None: ...
@overload
def load_investment_profile(info: str) -> Any: ...
@login_required
def load_investment_profile(info: str | None = None) -> Any:
    """Gets the information associated with the investment profile.

    These are the answers to the questionnaire filled out when the profile was made.

    Args:
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``user``, ``total_net_worth``, ``annual_income``, ``source_of_funds``,
        ``investment_objective``, ``investment_experience``, ``liquid_net_worth``,
        ``risk_tolerance``, ``tax_bracket``, ``time_horizon``, ``liquidity_needs``,
        ``investment_experience_collected``, ``suitability_verified``,
        ``option_trading_experience``, ``professional_trader``, ``understand_option_spreads``,
        ``interested_in_options``, ``updated_at``.
    """
    url = investment_profile_url()
    data = request_get(url)
    return filter_data(data, info)


@overload
def load_portfolio_profile(
    account_number: str | None = None, info: None = None
) -> JSONObject | None: ...
@overload
def load_portfolio_profile(account_number: str | None, info: str) -> Any: ...
@overload
def load_portfolio_profile(account_number: str | None = None, *, info: str) -> Any: ...
@login_required
def load_portfolio_profile(account_number: str | None = None, info: str | None = None) -> Any:
    """Gets the information associated with the portfolio's profile.

    This includes the withdrawable amount, the market value of the account, and the excess
    margin.

    Args:
        account_number: The Robinhood account number. If None, the first portfolio listed.
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``url``, ``account``, ``start_date``, ``market_value``, ``equity``,
        ``extended_hours_market_value``, ``extended_hours_equity``,
        ``extended_hours_portfolio_equity``, ``last_core_market_value``, ``last_core_equity``,
        ``last_core_portfolio_equity``, ``excess_margin``, ``excess_maintenance``,
        ``excess_margin_with_uncleared_deposits``,
        ``excess_maintenance_with_uncleared_deposits``, ``equity_previous_close``,
        ``portfolio_equity_previous_close``, ``adjusted_equity_previous_close``,
        ``adjusted_portfolio_equity_previous_close``, ``withdrawable_amount``,
        ``unwithdrawable_deposits``, ``unwithdrawable_grants``.
    """
    url = portfolio_profile_url(account_number)
    data = request_get(url) if account_number is not None else request_get(url, "indexzero")
    return filter_data(data, info)


@overload
def load_security_profile(info: None = None) -> JSONObject | None: ...
@overload
def load_security_profile(info: str) -> Any: ...
@login_required
def load_security_profile(info: str | None = None) -> Any:
    """Gets the information associated with the security profile.

    Args:
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``user``, ``object_to_disclosure``, ``sweep_consent``,
        ``control_person``, ``control_person_security_symbol``,
        ``security_affiliated_employee``, ``security_affiliated_firm_relationship``,
        ``security_affiliated_firm_name``, ``security_affiliated_person_name``,
        ``security_affiliated_address``, ``security_affiliated_address_subject``,
        ``security_affiliated_requires_duplicates``, ``stock_loan_consent_status``,
        ``agreed_to_rhs``, ``agreed_to_rhs_margin``, ``rhs_stock_loan_consent_status``,
        ``updated_at``.
    """
    url = security_profile_url()
    data = request_get(url)
    return filter_data(data, info)


@overload
def load_user_profile(info: None = None) -> JSONObject | None: ...
@overload
def load_user_profile(info: str) -> Any: ...
@login_required
def load_user_profile(info: str | None = None) -> Any:
    """Gets the information associated with the user profile.

    This includes the username, the email, and links to the URLs of the other profiles.

    Args:
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``url``, ``id``, ``id_info``, ``username``, ``email``,
        ``email_verified``, ``first_name``, ``last_name``, ``origin``, ``profile_name``,
        ``created_at``.
    """
    url = user_profile_url()
    data = request_get(url)
    return filter_data(data, info)


def account_profile_url(account_number: str | None = None) -> str:
    """Returns the URL of an account's profile.

    Args:
        account_number: The Robinhood account number. If None, the URL that lists all the
            user's accounts.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/accounts/" + account_number
    return "https://api.robinhood.com/accounts/?default_to_all_accounts=true"


def basic_profile_url() -> str:
    """Returns the URL of the user's basic profile."""
    return "https://api.robinhood.com/user/basic_info/"


def investment_profile_url() -> str:
    """Returns the URL of the user's investment profile."""
    return "https://api.robinhood.com/user/investment_profile/"


def portfolio_profile_url(account_number: str | None = None) -> str:
    """Returns the URL of a portfolio's profile.

    Args:
        account_number: The Robinhood account number. If None, the URL that lists all the
            portfolios.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/portfolios/" + account_number
    return "https://api.robinhood.com/portfolios/"


def security_profile_url() -> str:
    """Returns the URL of the user's security profile."""
    return "https://api.robinhood.com/user/additional_info/"


def user_profile_url() -> str:
    """Returns the URL of the user's profile."""
    return "https://api.robinhood.com/user/"
