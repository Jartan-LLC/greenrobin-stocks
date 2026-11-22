"""The one routine the option position reads share, and its account-number rule.

The reads differ only in endpoint, open flag and model, so their account rule, paging
and failures can't drift apart. The account number goes only in the ``account_numbers``
query value, never in the URL, so a caller's text can't add or change another parameter.
"""

from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate

_P = TypeVar("_P", bound=Model)


def check_account_number(value: object) -> str | None:
    """Read a caller's ``account_number``: ``None``, or a non-empty ``str`` sent as given.

    Args:
        value: The caller's ``account_number``.

    Returns:
        ``None``, or the value unchanged.

    Raises:
        TypeError: The value is neither ``None`` nor a ``str``.
        ValueError: The value is ``""``, which names no account.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"account_number must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    if value == "":
        msg = "account_number must not be empty"
        raise ValueError(msg)
    return value


def position_list(
    state: ClientState,
    url: str,
    model: type[_P],
    *,
    account_number: object,
    open_only: bool,
) -> Routine[list[_P]]:
    """Read every page of a position list into models, in Robinhood's order.

    Args:
        state: The client's state.
        url: The list's endpoint.
        model: The model each entry is read into.
        account_number: The caller's ``account_number``: ``None`` reads every account.
        open_only: Whether to ask Robinhood for non-zero positions only.

    Returns:
        One model per entry, nothing dropped.

    Raises:
        TypeError: As ``check_account_number`` raises it; nothing is sent.
        ValueError: As ``check_account_number`` raises it; nothing is sent.
        UnreadableFieldError: An entry can't be read.
        RequestFailedError: A page failed; no partial list is returned.
    """
    account = check_account_number(account_number)
    # The string "True", the form this endpoint is known to read; a Python True would go out
    # as "true".
    params = {"nonzero": "True"} if open_only else {}
    if account is not None:
        params["account_numbers"] = account
    items = yield from paginate(state, url, params=params or None)
    return [build(model, item) for item in items]
