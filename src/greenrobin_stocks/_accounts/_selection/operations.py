"""The account-selection operations, the ones other areas call included, and their URLs.

Each operation checks its input's form before its first request and remembers nothing: each
call that needs the listing reads it again. Requests go through the request path, whose
exceptions reach the caller unchanged, a 404 included.
"""

from typing import cast

from greenrobin_stocks._accounts._selection.models import Account, Portfolio
from greenrobin_stocks._accounts._selection.rules import (
    OrderAccount,
    account_number_of,
    check_account_number,
    default_account,
    listed_entries,
    listed_number,
    order_account,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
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


def resolve_account(state: ClientState, account_number: str | None = None) -> Routine[OrderAccount]:
    """Resolve the account an order acts on: the one given, or the marked default.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, with its checked number and its URL.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read, or the account has no URL or no number,
            or a number that isn't ASCII letters and digits.
    """
    return order_account((yield from choose_account(state, account_number)))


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


def listed_account_number(state: ClientState, account_number: object = None) -> Routine[str]:
    """Return the listed number: the given one in the listing's spelling, or the default's.

    A given number is checked for its form before anything is sent, then matched against one
    read of the listing by ``listed_entries``. Without one, that read gives the account
    Robinhood marks as the default. Only the listing values named under Raises are read, so an
    unreadable value anywhere else in the listing doesn't fail the call.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default's.

    Returns:
        The account's number, as the listing spells it.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts.
        UnreadableFieldError: A listing entry isn't an object; with a number, an entry's
            ``account_number`` isn't a string; without one, an entry's ``is_default`` can't
            be read, or the default has no number, one that isn't ASCII letters and digits,
            or a value ``Account`` can't read.
    """
    if account_number is not None:
        check_account_number(account_number)
    entries = yield from list_account_entries(state)
    if account_number is None:
        return account_number_of(default_account(entries))
    # listed_entries returns only entries whose number is ASCII letters and digits.
    return cast("str", listed_number(listed_entries(entries, account_number)[0]))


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
