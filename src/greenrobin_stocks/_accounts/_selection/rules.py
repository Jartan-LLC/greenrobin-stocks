"""The account-number check and the default-account rule: pure, sending nothing."""

from collections.abc import Sequence

from greenrobin_stocks._accounts._selection.errors import DefaultAccountError
from greenrobin_stocks._accounts._selection.models import Account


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
    if not (value.isascii() and value.isalnum()):
        msg = "account_number must be a non-empty string of ASCII letters and digits only"
        raise ValueError(msg)
    return value


def default_account(accounts: Sequence[Account]) -> Account:
    """Choose the one account Robinhood marks as the default.

    Only ``is_default`` is read: an account whose marker is absent or null counts as not
    marked, and list order, type and state never decide.

    Args:
        accounts: Every account of the listing.

    Returns:
        The one account whose ``is_default`` is ``True``.

    Raises:
        DefaultAccountError: None or several are marked, the listing empty included.
    """
    marked = [account for account in accounts if account.is_default is True]
    if len(marked) != 1:
        raise DefaultAccountError(listed=len(accounts), marked=len(marked))
    return marked[0]
