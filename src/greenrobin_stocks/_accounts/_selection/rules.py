"""The account-number checks, the listing match, the default account and the order account.

Each is pure: it sends nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from greenrobin_stocks._accounts._selection.errors import DefaultAccountError
from greenrobin_stocks._accounts._selection.models import Account
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import JSONValue

UNLISTED_MESSAGE = "account_number isn't one of the accounts Robinhood lists for this login"
CASE_MESSAGE = "account_number matches more than one listed account when letter case is ignored"


def check_account_number(value: object) -> str:
    """Check an ``account_number`` before it goes into a request's path.

    Only ASCII letters and digits are accepted, so a value can't change the path or the
    query it is put in. The errors name the argument and the rule, never the value.

    Args:
        value: The caller's ``account_number``.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty, or holds anything but ASCII letters and digits.
    """
    if not isinstance(value, str):
        msg = "account_number must be a string of ASCII letters and digits"
        raise TypeError(msg)
    if not is_account_number(value):
        msg = "account_number must be a non-empty string of ASCII letters and digits only"
        raise ValueError(msg)
    return value


def is_account_number(value: str) -> bool:
    """Whether ``value`` passes the account-number rule: non-empty, ASCII letters and digits."""
    return value.isascii() and value.isalnum()


def account_number_of(account: Account) -> str:
    """Return the account's number, for a request that names the account.

    The number goes into a request's path, so it is held to ``check_account_number``'s rule.
    A number that fails it is Robinhood's, so the error is an ``UnreadableFieldError`` naming
    the field.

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


def listed_entries(entries: Sequence[JSONValue], account_number: object) -> tuple[JSONValue, ...]:
    """Return the listing entries matching ``account_number``, as received, in the listing's order.

    An entry matches when its number equals ``account_number``; if none does, entries match
    when their number equals it ignoring ASCII letter case. Only a listed number of ASCII
    letters and digits is compared, so every match holds the listing's spelling of one number.

    Args:
        entries: Every entry of the listing, as received.
        account_number: The caller's ``account_number``.

    Returns:
        The matching entries, unchanged and unbuilt; never empty.

    Raises:
        TypeError: ``account_number`` isn't a ``str``.
        ValueError: ``account_number`` isn't ASCII letters and digits, matches no entry, or
            matches entries whose numbers differ only in letter case.
        UnreadableFieldError: An entry isn't a JSON object, or its ``account_number`` isn't
            a string.
    """
    wanted = check_account_number(account_number)
    numbered = [(entry, listed_number(entry)) for entry in entries]
    comparable = [
        (entry, number)
        for entry, number in numbered
        if number is not None and is_account_number(number)
    ]
    matched = [(entry, number) for entry, number in comparable if number == wanted] or [
        (entry, number) for entry, number in comparable if number.lower() == wanted.lower()
    ]
    if not matched:
        raise ValueError(UNLISTED_MESSAGE)
    if len({number for _, number in matched}) > 1:
        raise ValueError(CASE_MESSAGE)
    return tuple(entry for entry, _ in matched)


def listed_number(entry: JSONValue) -> str | None:
    """Read one listing entry's ``account_number`` as ``Account`` reads it, building nothing.

    Raises:
        UnreadableFieldError: ``entry`` isn't an object, or its number isn't a string; with
            the message ``Account`` gives.
    """
    if not isinstance(entry, dict):
        msg = "Account: expected a JSON object"
        raise UnreadableFieldError(msg)
    number = entry.get("account_number")
    if number is None or isinstance(number, str):
        return number
    msg = "Account.account_number: expected a string"
    raise UnreadableFieldError(msg)


@dataclass(frozen=True)
class OrderAccount:
    """An account an order can name: its record, with its number and URL checked present.

    Attributes:
        account: The account's record.
        number: Its number, held to the account-number rule.
        url: Its URL, which an order body names it by.
    """

    account: Account
    number: str
    url: str


def order_account(account: Account) -> OrderAccount:
    """Check that an order can name the account, by its number and its URL.

    Raises:
        UnreadableFieldError: The account has no number, or one that isn't ASCII letters
            and digits, or has no URL.
    """
    number = account_number_of(account)
    if account.url is None:
        msg = "Account.url: expected a string"
        raise UnreadableFieldError(msg)
    return OrderAccount(account=account, number=number, url=account.url)


def default_account(entries: Sequence[JSONValue]) -> Account:
    """Choose the one account Robinhood marks as the default, building only that one.

    Only ``is_default`` decides; an absent, null or ``""`` marker counts as not marked.
    Only the chosen entry is built, so an unreadable value in another account doesn't stop
    the choice.

    Args:
        entries: Every entry of the listing, as received.

    Returns:
        The account built from the one entry whose ``is_default`` is ``true``.

    Raises:
        DefaultAccountError: None or several entries are marked, or the listing is empty.
        UnreadableFieldError: An entry isn't a JSON object, or its ``is_default`` isn't a
            boolean, null or ``""``; or the chosen entry holds a value its model can't read.
    """
    marked = [entry for entry in entries if _is_marked(entry)]
    if len(marked) != 1:
        raise DefaultAccountError(listed=len(entries), marked=len(marked))
    return build(Account, marked[0])


def _is_marked(entry: JSONValue) -> bool:
    """Read one entry's ``is_default``, raising as building the entry would for its value."""
    if not isinstance(entry, dict):
        msg = "Account: expected a JSON object"
        raise UnreadableFieldError(msg)
    marker = entry.get("is_default")
    if marker is None or marker == "":
        return False
    if not isinstance(marker, bool):
        msg = "Account.is_default: expected true or false"
        raise UnreadableFieldError(msg)
    return marker
