"""The routines the option position reads share.

The reads differ only in endpoint, open flag and model, so their account rule, paging and
failures can't drift apart. The accounts are checked and matched against the account
listing before the first position read; each account is then read on its own, named in the
``account_numbers`` query value, and every position is checked to be of an account asked.
"""

from typing import TypeVar

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_of_read,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._positions.models import OptionAggregatePosition, OptionPosition
from greenrobin_stocks._request import paginate

_P = TypeVar("_P", OptionPosition, OptionAggregatePosition)

# What one entry of each model is, as the account check's error names it.
_RECORD: dict[type[OptionPosition | OptionAggregatePosition], str] = {
    OptionPosition: "a position",
    OptionAggregatePosition: "a strategy",
}


def account_positions(
    state: ClientState,
    url: str,
    model: type[_P],
    *,
    account_number: object,
    open_only: bool,
) -> Routine[list[_P]]:
    """Read the positions of the default account, or of the accounts given, into models.

    Args:
        state: The client's state.
        url: The list's endpoint.
        model: The model each entry is read into.
        account_number: The caller's ``account_number``: ``None``, a ``str``, or a sequence of
            ``str``.
        open_only: Whether to ask Robinhood for non-zero positions only.

    Returns:
        One model per entry, in the order of the accounts asked, each account's in
        Robinhood's order.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; nothing is sent.
        ValueError: A number in ``account_number`` isn't ASCII letters and digits, or the sequence
            is empty, with nothing sent; or a number isn't one the listing holds, or matches two
            listed numbers only when letter case is ignored.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
            lists several and marks none or several as the default.
        UnreadableFieldError: A listing entry or an entry can't be read.
        UnexpectedResponseError: As ``position_list``; or a page of the account listing isn't
            a page of results.
        RequestFailedError: A request failed; no partial list is returned.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    return (yield from position_list(state, url, model, accounts, open_only=open_only))


def position_list(
    state: ClientState,
    url: str,
    model: type[_P],
    accounts: AccountsAsked,
    *,
    open_only: bool,
) -> Routine[list[_P]]:
    """Read every page of each asked account's position list into models, one account at a time.

    Args:
        state: The client's state.
        url: The list's endpoint.
        model: The model each entry is read into.
        accounts: The accounts asked and the listing's numbers.
        open_only: Whether to ask Robinhood for non-zero positions only.

    Returns:
        One model per entry, nothing dropped, in the order of ``accounts.asked``, each
        account's in Robinhood's order.

    Raises:
        UnreadableFieldError: An entry can't be read.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an entry is of another account than the one its read was for, or
            names none.
        RequestFailedError: A page failed; no partial list is returned.
    """
    found: list[_P] = []
    for number in accounts.asked:
        # Sent as every other open read sends it; this endpoint was seen to honour both
        # "true" and "True", and to return zero-quantity positions without the filter.
        params = {"nonzero": "true"} if open_only else {}
        params["account_numbers"] = number
        items = yield from paginate(state, url, params=params)
        for item in items:
            position = build(model, item)
            account_of_read(
                position.account_number,
                accounts.listed,
                (number,),
                record=_RECORD[model],
                url=url,
                body=position.raw,
            )
            found.append(position)
    return found
