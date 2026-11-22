"""The account-number check and the default-account rule: pure, sending nothing."""

from collections.abc import Sequence

from greenrobin_stocks._accounts._selection.errors import DefaultAccountError
from greenrobin_stocks._accounts._selection.models import Account
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import JSONValue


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


def default_account(entries: Sequence[JSONValue]) -> Account:
    """Choose the one account Robinhood marks as the default, building only that one.

    Only ``is_default`` is read to choose, on every entry and as ``Account`` reads it: a
    marker absent, null or ``""`` counts as not marked, and list order, type and state never
    decide. Only the chosen entry is built, so a value another account holds that its model
    can't read doesn't stop the choice.

    Args:
        entries: Every entry of the listing, as received.

    Returns:
        The account built from the one entry whose ``is_default`` is ``true``.

    Raises:
        DefaultAccountError: None or several are marked, the listing empty included.
        UnreadableFieldError: An entry isn't a JSON object, or its ``is_default`` is
            neither ``true``, ``false``, null, ``""`` nor absent, whichever account it is;
            or the chosen entry holds a value its model can't read.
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
