"""The account-selection operations, the ones other areas call included, and their URLs.

Each operation checks its input before its first request and remembers nothing: a call
without an account number reads the listing again. Requests go through the request path,
whose exceptions reach the caller unchanged, a 404 included.
"""

from greenrobin_stocks._accounts._selection.models import Account, Portfolio
from greenrobin_stocks._accounts._selection.rules import (
    check_account_number,
    default_account,
    is_account_number,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import JSONValue, paginate, request

API = "https://api.robinhood.com"
ACCOUNTS_URL = f"{API}/accounts/"
PORTFOLIOS_URL = f"{API}/portfolios/"
# Strings, so every client sends exactly this query.
LISTING_PARAMS = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}


def list_accounts(state: ClientState) -> Routine[list[Account]]:
    """Read every account Robinhood lists, of every type, reading every page.

    Args:
        state: The client's state.

    Returns:
        Every listed account, in Robinhood's order, unfiltered; ``[]`` for none.

    Raises:
        UnreadableFieldError: An entry holds a value its model can't read.
    """
    entries = yield from list_account_entries(state)
    return [build(Account, entry) for entry in entries]


def list_account_entries(state: ClientState) -> Routine[list[JSONValue]]:
    """Read every page of the account listing, with ``list_accounts``' query, building nothing.

    For a read that picks or checks accounts on each entry and builds only those it keeps.

    Args:
        state: The client's state.

    Returns:
        Every listed entry as received, in Robinhood's order; ``[]`` for none.
    """
    return (yield from paginate(state, ACCOUNTS_URL, params=LISTING_PARAMS))


def read_account(state: ClientState, account_number: str) -> Routine[Account]:
    """Read one account's record, with one request.

    Args:
        state: The client's state.
        account_number: The account's number; checked before anything is sent.

    Returns:
        The account.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        UnreadableFieldError: The record holds a value its model can't read.
    """
    number = check_account_number(account_number)
    value = yield from request(state, "GET", f"{ACCOUNTS_URL}{number}/")
    return build(Account, value)


def choose_account(state: ClientState, account_number: str | None = None) -> Routine[Account]:
    """Read the account a call acts on: the one given, or the marked default, as sent.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, any of whose fields may be absent.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read.
    """
    if account_number is None:
        return default_account((yield from list_account_entries(state)))
    return (yield from read_account(state, account_number))


def resolve_account(state: ClientState, account_number: str | None = None) -> Routine[Account]:
    """Resolve the account an order acts on: the one given, or the marked default.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, whose ``account_number`` and ``url`` are both present.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read, or the account has no URL or no number,
            or a number that isn't ASCII letters and digits.
    """
    return _usable((yield from choose_account(state, account_number)))


def resolve_account_number(state: ClientState, account_number: str | None = None) -> Routine[str]:
    """Resolve the number of the account a call acts on, reading no record when given one.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default's.

    Returns:
        ``account_number`` itself when given, with nothing sent; else the default's number.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read, or the default has no number, or one
            that isn't ASCII letters and digits.
    """
    if account_number is not None:
        return check_account_number(account_number)
    account = default_account((yield from list_account_entries(state)))
    return account_number_of(account)


def read_portfolio(state: ClientState, account_number: str) -> Routine[Portfolio]:
    """Read one account's portfolio profile, with one request.

    Args:
        state: The client's state.
        account_number: The account's number; checked before anything is sent.

    Returns:
        The portfolio.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        UnreadableFieldError: The record holds a value its model can't read.
    """
    number = check_account_number(account_number)
    value = yield from request(state, "GET", f"{PORTFOLIOS_URL}{number}/")
    return build(Portfolio, value)


def portfolio_profile(state: ClientState, account_number: str | None) -> Routine[Portfolio]:
    """Read the portfolio of the given account, or of the marked default.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default's.

    Returns:
        The portfolio.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read, or the default has no number, or one
            that isn't ASCII letters and digits.
    """
    number = yield from resolve_account_number(state, account_number)
    return (yield from read_portfolio(state, number))


def account_number_of(account: Account) -> str:
    """Return the account's number, for a request that names the account.

    The number Robinhood sent goes into a request's path as a caller's does, so it is held
    to the same rule. One that fails it is a value from Robinhood the library can't use,
    not the caller's mistake, so the error names the field rather than the argument.

    Raises:
        UnreadableFieldError: The account has no number, or one that isn't ASCII letters
            and digits.
    """
    number = account.account_number
    if number is None:
        msg = "Account.account_number: expected a string"
        raise UnreadableFieldError(msg)
    if not is_account_number(number):
        msg = "Account.account_number: expected a string of ASCII letters and digits"
        raise UnreadableFieldError(msg)
    return number


def _usable(account: Account) -> Account:
    """Refuse an account an order couldn't name: one without its number or its URL."""
    account_number_of(account)
    if account.url is None:
        msg = "Account.url: expected a string"
        raise UnreadableFieldError(msg)
    return account
