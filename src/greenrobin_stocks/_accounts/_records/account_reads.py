"""The per-account record read the positions, the open tax lots and the dividends share.

It reads each asked account in order, every page, and checks each record is of the account
its read was sent for, as ``account_of_read`` checks it. Where a record's account is read
from stays each read's own: a dividend's from the entry as received, before it is built, a
position's and a lot's from the built record. A foreign record holding an unreadable value
raises ``UnexpectedResponseError`` from the first and ``UnreadableFieldError`` from the second.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Generic, TypeVar

from greenrobin_stocks._accounts._selection import AccountsAsked, account_of_read
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import JSONValue, paginate

M = TypeVar("M", bound=Model)


@dataclass(frozen=True)
class EntryAccount:
    """A record's account read from the entry as received, checked before the record is built.

    Attributes:
        number: The account number the entry names, ``None`` for none; it raises as the
            model would for an entry it can't read.
    """

    number: Callable[[JSONValue], str | None]


@dataclass(frozen=True)
class BuiltAccount(Generic[M]):
    """A record's account read from the built record, checked after the build.

    Attributes:
        number: The account number the record names, ``None`` for none.
    """

    number: Callable[[M], str | None]


def read_each_account(  # noqa: PLR0913 -- each read passes its own model, URL and record name
    state: ClientState,
    accounts: AccountsAsked,
    model: type[M],
    account: EntryAccount | BuiltAccount[M],
    *,
    record: str,
    read: Callable[[str], tuple[str, Mapping[str, str]]],
) -> Routine[list[M]]:
    """Read every page of each asked account's records, one account at a time, in order.

    Args:
        state: The client's state.
        accounts: The accounts to read, and the listing's numbers to match a record's number
            against; ``listed`` empty compares exactly.
        model: The records' model.
        account: Where a record's account is read, and so whether it is checked before or
            after the build.
        record: The record as an error names it, such as ``"a position"``.
        read: An account's number to the URL and the query its read sends; the URL is the
            error's ``url``.

    Returns:
        Every record, account by account, each account's in Robinhood's order; no partial
        list on a failure.

    Raises:
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a record is of another account than the one its read was for, or names
            none.
        UnreadableFieldError: A record holds a value its model can't read.
    """
    found: list[M] = []
    for number in accounts.asked:
        url, params = read(number)
        sent = (number,)
        for entry in (yield from paginate(state, url, params=params)):
            if isinstance(account, EntryAccount):
                named = account.number(entry)
                account_of_read(named, accounts.listed, sent, record=record, url=url, body=entry)
                found.append(build(model, entry))
                continue
            built = build(model, entry)
            named = account.number(built)
            account_of_read(named, accounts.listed, sent, record=record, url=url, body=built.raw)
            found.append(built)
    return found
