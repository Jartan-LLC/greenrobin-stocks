"""Contains functions for banking: transfers, linked accounts, notifications and payments."""

from typing import Any, overload
from uuid import uuid4

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.request import JSONObject, filter_data, request_get, request_post


@overload
def get_notifications(info: None = None) -> list[JSONObject]: ...
@overload
def get_notifications(info: str) -> list[Any]: ...
@login_required
def get_notifications(info: str | None = None) -> Any:
    """Returns a list of notifications.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each notification. If ``info`` is given, a
        list of that key's values instead.
    """
    url = notifications_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@login_required
def get_latest_notification() -> JSONObject | None:
    """Returns the time of the latest notification.

    Returns:
        A dictionary of key/value pairs, with one key: 'last_viewed_at'.
    """
    url = notifications_url(True)
    return request_get(url)


@overload
def get_wire_transfers(info: None = None) -> list[JSONObject]: ...
@overload
def get_wire_transfers(info: str) -> list[Any]: ...
@login_required
def get_wire_transfers(info: str | None = None) -> Any:
    """Returns a list of wire transfers.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each wire transfer. If ``info`` is given,
        a list of that key's values instead.
    """
    url = wiretransfers_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: None = None
) -> JSONObject | None: ...
@overload
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: str
) -> Any: ...
@login_required
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: str | None = None
) -> Any:
    """Submits a post request to withdraw a certain amount of money to a bank account.

    Args:
        ach_relationship: The URL of the bank account to withdraw the money to.
        amount: The amount of money to withdraw.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for the transaction.
    """
    url = banktransfers_url()
    payload = {
        "amount": amount,
        "direction": "withdraw",
        "ach_relationship": ach_relationship,
        "ref_id": str(uuid4()),
    }
    data = request_post(url, payload)
    return filter_data(data, info)


@overload
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: None = None
) -> JSONObject | None: ...
@overload
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: str
) -> Any: ...
@login_required
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: str | None = None
) -> Any:
    """Submits a post request to deposit a certain amount of money from a bank account to Robinhood.

    Args:
        ach_relationship: The URL of the bank account to deposit the money from.
        amount: The amount of money to deposit.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for the transaction.
    """
    url = banktransfers_url()
    payload = {
        "amount": amount,
        "direction": "deposit",
        "ach_relationship": ach_relationship,
        "ref_id": str(uuid4()),
    }
    data = request_post(url, payload)
    return filter_data(data, info)


@overload
def get_linked_bank_accounts(info: None = None) -> list[JSONObject]: ...
@overload
def get_linked_bank_accounts(info: str) -> list[Any]: ...
@login_required
def get_linked_bank_accounts(info: str | None = None) -> Any:
    """Returns all linked bank accounts.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each bank.
    """
    url = linked_url()
    data = request_get(url, "results")
    return filter_data(data, info)


@overload
def get_bank_account_info(bank_id: str, info: None = None) -> JSONObject | None: ...
@overload
def get_bank_account_info(bank_id: str, info: str) -> Any: ...
@login_required
def get_bank_account_info(bank_id: str, info: str | None = None) -> Any:
    """Returns a single dictionary of bank information.

    Args:
        bank_id: The bank id.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the bank. If ``info`` is given, the value of that
        key instead.
    """
    url = linked_url(bank_id)
    data = request_get(url)
    return filter_data(data, info)


@login_required
def unlink_bank_account(bank_id: str) -> JSONObject | None:
    """Unlinks a bank account.

    Args:
        bank_id: The bank id.

    Returns:
        The data the POST request returns.
    """
    url = linked_url(bank_id, True)
    return request_post(url)


@overload
def get_bank_transfers(direction: str | None = None, info: None = None) -> list[JSONObject]: ...
@overload
def get_bank_transfers(direction: str | None, info: str) -> list[Any]: ...
@overload
def get_bank_transfers(direction: str | None = None, *, info: str) -> list[Any]: ...
@login_required
def get_bank_transfers(direction: str | None = None, info: str | None = None) -> Any:
    """Returns all bank transfers made for the account.

    Args:
        direction: None or 'received'. If None, returns the withdrawals and deposits
            initiated from Robinhood. If 'received', returns the transfers initiated from
            your bank rather than Robinhood.
        info: Will filter the results to get a specific value. 'direction' gives whether it
            was a deposit or a withdrawal.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    url = banktransfers_url(direction)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_unified_transfers(info: None = None) -> list[JSONObject]: ...
@overload
def get_unified_transfers(info: str) -> list[Any]: ...
@login_required
def get_unified_transfers(info: str | None = None) -> Any:
    """Returns all transfers made for the account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    url = unifiedtransfers_url()
    data = request_get(url, "results")
    return filter_data(data, info)


@overload
def get_card_transactions(info: None = None) -> list[JSONObject]: ...
@overload
def get_card_transactions(info: str) -> list[Any]: ...
@login_required
def get_card_transactions(info: str | None = None) -> Any:
    """Returns all debit card transactions made on the account.

    Args:
        info: Will filter the results to get a specific value. 'direction' gives if it was
            debit or credit.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    payload = None
    if type:
        payload = {"type": type}

    url = cardtransactions_url()
    data = request_get(url, "pagination", payload)
    return filter_data(data, info)


@overload
def get_stock_loan_payments(info: None = None) -> list[JSONObject]: ...
@overload
def get_stock_loan_payments(info: str) -> list[Any]: ...
@login_required
def get_stock_loan_payments(info: str | None = None) -> Any:
    """Returns a list of loan payments.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each payment. If ``info`` is given, a list
        of that key's values instead.
    """
    url = stockloan_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_interest_payments(info: None = None) -> list[JSONObject]: ...
@overload
def get_interest_payments(info: str) -> list[Any]: ...
@login_required
def get_interest_payments(info: str | None = None) -> Any:
    """Returns a list of interest payments.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each interest payment. If ``info`` is
        given, a list of that key's values instead.
    """
    url = interest_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_margin_interest(info: None = None) -> list[JSONObject]: ...
@overload
def get_margin_interest(info: str) -> list[Any]: ...
@login_required
def get_margin_interest(info: str | None = None) -> Any:
    """Returns a list of margin interest.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each interest. If ``info`` is given, a
        list of that key's values instead.
    """
    url = margininterest_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_subscription_fees(info: None = None) -> list[JSONObject]: ...
@overload
def get_subscription_fees(info: str) -> list[Any]: ...
@login_required
def get_subscription_fees(info: str | None = None) -> Any:
    """Returns a list of subscription fees.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each fee. If ``info`` is given, a list of
        that key's values instead.
    """
    url = subscription_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_referrals(info: None = None) -> list[JSONObject]: ...
@overload
def get_referrals(info: str) -> list[Any]: ...
@login_required
def get_referrals(info: str | None = None) -> Any:
    """Returns a list of referrals.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each referral. If ``info`` is given, a
        list of that key's values instead.
    """
    url = referral_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


def banktransfers_url(direction: str | None = None) -> str:
    """Returns the URL of the bank transfers.

    Args:
        direction: 'received' for the transfers initiated from the bank. Any other value
            gives the transfers initiated from Robinhood.

    Returns:
        The URL.
    """
    if direction == "received":
        return "https://api.robinhood.com/ach/received/transfers/"
    return "https://api.robinhood.com/ach/transfers/"


def cardtransactions_url() -> str:
    """Returns the URL of the debit card transactions."""
    return "https://minerva.robinhood.com/history/transactions/"


def unifiedtransfers_url() -> str:
    """Returns the URL of the unified transfers."""
    return "https://bonfire.robinhood.com/paymenthub/unified_transfers/"


def withdrawl_url(bank_id: str) -> str:
    """Returns the URL of a linked bank account.

    Args:
        bank_id: The bank account's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/ach/relationships/{bank_id}/"


def linked_url(bank_id: str | None = None, unlink: bool = False) -> str:
    """Returns the URL of the linked bank accounts, or of one of them.

    Args:
        bank_id: The bank account's ID. If None, the URL that lists all of them.
        unlink: If True, the URL to unlink the bank account ``bank_id``.

    Returns:
        The URL.
    """
    if unlink:
        return f"https://api.robinhood.com/ach/relationships/{bank_id}/unlink/"
    if bank_id:
        return f"https://api.robinhood.com/ach/relationships/{bank_id}/"
    return "https://api.robinhood.com/ach/relationships/"


def margininterest_url() -> str:
    """Returns the URL of the margin interest charges."""
    return "https://api.robinhood.com/cash_journal/margin_interest_charges/"


def notifications_url(tracker: bool = False) -> str:
    """Returns the URL of the notifications.

    Args:
        tracker: If True, the URL of the notification tracker. Otherwise the URL of the
            notification devices.

    Returns:
        The URL.
    """
    if tracker:
        return "https://api.robinhood.com/midlands/notifications/notification_tracker/"
    return "https://api.robinhood.com/notifications/devices/"


def referral_url() -> str:
    """Returns the URL of the referrals."""
    return "https://api.robinhood.com/midlands/referral/"


def stockloan_url() -> str:
    """Returns the URL of the stock loan payments."""
    return "https://api.robinhood.com/accounts/stock_loan_payments/"


def interest_url() -> str:
    """Returns the URL of the interest payments."""
    return "https://api.robinhood.com/accounts/sweeps/"


def subscription_url() -> str:
    """Returns the URL of the subscription fees."""
    return "https://api.robinhood.com/subscription/subscription_fees/"


def wiretransfers_url() -> str:
    """Returns the URL of the wire transfers."""
    return "https://api.robinhood.com/wire/transfers"
