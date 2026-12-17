"""The account-selection operations, the ones other areas call included, and their URLs.

Each operation checks its input's form before its first request and remembers nothing: each
call that needs the account reads the listing again, with or without a number, and a given
number is matched against it. Requests go through the request path, whose exceptions reach
the caller unchanged.
"""

from dataclasses import dataclass

from greenrobin_stocks._accounts._selection.models import Account, Portfolio
from greenrobin_stocks._accounts._selection.rules import (
    API,
    AccountsAsked,
    OrderAccount,
    account_number_of,
    check_account_number,
    default_entry,
    entry_number,
    listed_entries,
    listed_numbers,
    order_account,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, paginate, request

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


def choose_account(state: ClientState, account_number: str | None = None) -> Routine[Account]:
    """Build the account a call acts on, the one given or the default, from one listing read.

    Only the chosen entry is built, so an unreadable value in another account doesn't fail
    the call.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, any of whose fields may be absent.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts.
        UnreadableFieldError: A listed entry isn't a JSON object; with a number, an entry's
            ``account_number`` isn't a string; without one, an entry's ``is_default`` isn't
            ``true``, ``false``, ``null`` or ``""``; or the account's entry holds a value its model
            can't read.
    """
    return build(Account, (yield from listed_account_entry(state, account_number)))


@dataclass(frozen=True)
class ChosenAccount:
    """The account a single-account call acts on, from one read of the listing.

    Attributes:
        account: The account, built from its listing entry.
        number: Its number, checked by ``account_number_of``.
        listed: ``listed_numbers`` of the same listing, for ``asked_account_number`` to match a
            record's number against.
    """

    account: Account
    number: str
    listed: tuple[str, ...]


def read_chosen_account(
    state: ClientState, account_number: object = None
) -> Routine[ChosenAccount]:
    """Choose the account as ``choose_account`` does, with its checked number and the listing's.

    The listing is read once. The steps fail in this order: the number's form, before any
    request; the listing; the entry chosen; the account built; its number checked.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, its number and the listing's numbers.

    Raises:
        TypeError: As ``choose_account`` raises it.
        ValueError: As ``choose_account`` raises it.
        DefaultAccountError: As ``choose_account`` raises it.
        UnexpectedResponseError: As ``choose_account`` raises it.
        UnreadableFieldError: As ``choose_account`` raises it, or the account has no number or
            one that isn't ASCII letters and digits.
    """
    entries, entry = yield from _listing_and_entry(state, account_number)
    account = build(Account, entry)
    listed = listed_numbers(entries)
    return ChosenAccount(account=account, number=account_number_of(account), listed=listed)


def resolve_account(state: ClientState, account_number: str | None = None) -> Routine[OrderAccount]:
    """Resolve the account an order acts on: the one given, or the default account.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default.

    Returns:
        The account, with its checked number and its URL.

    Raises:
        TypeError: As ``choose_account`` raises it.
        ValueError: As ``choose_account`` raises it.
        DefaultAccountError: As ``choose_account`` raises it.
        UnexpectedResponseError: As ``choose_account`` raises it.
        UnreadableFieldError: As ``choose_account`` raises it, or the account has no URL, no
            number, or a number that isn't ASCII letters and digits, or a URL that doesn't
            name its number.
    """
    return order_account((yield from choose_account(state, account_number)))


def listed_account_number(state: ClientState, account_number: object = None) -> Routine[str]:
    """Return the listed number: the given one in the listing's spelling, or the default's.

    A given number is checked for its form before anything is sent, then matched against one
    read of the listing by ``listed_entries``. Without one, that read gives the default account:
    the one Robinhood marks, or the only listed account. Only the listing values named under
    Raises are read and nothing is built, so an unreadable value anywhere else in the listing
    doesn't fail the call.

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
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts.
        UnreadableFieldError: A listed entry isn't a JSON object; with a number, an entry's
            ``account_number`` isn't a string; without one, an entry's ``is_default`` isn't
            ``true``, ``false``, ``null`` or ``""``, or the default has no number or one that isn't
            ASCII letters and digits.
    """
    return entry_number((yield from listed_account_entry(state, account_number)))


def listed_account_entry(state: ClientState, account_number: object = None) -> Routine[JSONValue]:
    """Return the listing entry of the given account, or of the default, unbuilt.

    A given number is checked for its form before anything is sent, then matched against one
    read of the listing by ``listed_entries``; the first matching entry is returned. Without
    one, that read gives ``default_entry``'s entry. For a caller that builds ``Account`` from
    the entry.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default's.

    Returns:
        The entry, as received.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts.
        UnreadableFieldError: A listed entry isn't a JSON object; with a number, an entry's
            ``account_number`` isn't a string; without one, an entry's ``is_default`` isn't
            ``true``, ``false``, ``null`` or ``""``.
    """
    _, entry = yield from _listing_and_entry(state, account_number)
    return entry


def _listing_and_entry(
    state: ClientState, account_number: object
) -> Routine[tuple[list[JSONValue], JSONValue]]:
    """Read the listing once; return it and ``listed_account_entry``'s entry."""
    if account_number is not None:
        # Refuses a malformed number before any request; listed_entries checks it again.
        check_account_number(account_number)
    entries = yield from list_account_entries(state)
    if account_number is None:
        return entries, default_entry(entries)
    return entries, listed_entries(entries, account_number)[0]


def read_accounts_asked(
    state: ClientState, numbers: str | tuple[str, ...] | None
) -> Routine[AccountsAsked]:
    """Read the listing once and match the accounts a collection method was given.

    ``numbers`` is ``checked_account_numbers``' result, so its form is already checked. Each number
    is matched by ``listed_entries``, a sequence's entry named ``account_number[i]`` in its errors;
    two numbers matching one listed spelling are one account, the first kept.

    Args:
        state: The client's state.
        numbers: ``None`` for the default account, one number, or a tuple of them.

    Returns:
        The accounts asked and the listing's numbers.

    Raises:
        ValueError: A number isn't one of the listed accounts, or matches two of them only
            when letter case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts.
        UnreadableFieldError: A listed entry isn't a JSON object; with a number, an entry's
            ``account_number`` isn't a string; without one, an entry's ``is_default`` isn't
            ``true``, ``false``, ``null`` or ``""``, or the default account has no number or one
            that isn't ASCII letters and digits.
    """
    entries = yield from list_account_entries(state)
    listed = listed_numbers(entries)
    if numbers is None:
        return AccountsAsked(asked=(entry_number(default_entry(entries)),), listed=listed)
    named = (
        [(numbers, "account_number")]
        if isinstance(numbers, str)
        else [(number, f"account_number[{index}]") for index, number in enumerate(numbers)]
    )
    matched = (
        entry_number(listed_entries(entries, number, name=name)[0]) for number, name in named
    )
    return AccountsAsked(asked=tuple(dict.fromkeys(matched)), listed=listed)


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
    """Read the portfolio of the given account, or of the default account.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default's.

    Returns:
        The portfolio.

    Raises:
        TypeError: As ``listed_account_number`` raises it.
        ValueError: As ``listed_account_number`` raises it.
        DefaultAccountError: As ``listed_account_number`` raises it.
        UnexpectedResponseError: As ``listed_account_number`` raises it.
        UnreadableFieldError: As ``listed_account_number`` raises it, or the portfolio holds a
            value its model can't read.
    """
    number = yield from listed_account_number(state, account_number)
    return (yield from read_portfolio(state, number))
