"""The one routine the option position reads share.

The reads differ only in endpoint, open flag and model, so their account rule, paging
and failures can't drift apart. The account number is held to the rule every
``account_number`` read follows, and goes only in the ``account_numbers`` query value.
"""

from typing import TypeVar

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate

_P = TypeVar("_P", bound=Model)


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
        TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is sent.
        ValueError: ``account_number`` is empty, or holds anything but ASCII letters and
            digits; nothing is sent.
        UnreadableFieldError: An entry can't be read.
        RequestFailedError: A page failed; no partial list is returned.
    """
    account = None if account_number is None else check_account_number(account_number)
    # The string "True" is the form sent; a Python True would go out as "true". Unverified
    # against this endpoint.
    params = {"nonzero": "True"} if open_only else {}
    if account is not None:
        params["account_numbers"] = account
    items = yield from paginate(state, url, params=params or None)
    return [build(model, item) for item in items]
