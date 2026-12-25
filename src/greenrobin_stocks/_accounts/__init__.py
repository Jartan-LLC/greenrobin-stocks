"""The accounts slot: account listing, records, holdings and portfolio history.

It composes its sub-packages ``_selection``, ``_records``, ``_holdings`` and ``_history``, in
that order, into the slot names ``greenrobin_stocks._core.seam`` describes: ``SyncMethods``,
``AsyncMethods``, ``__all__``, ``construct`` and ``CLIENT_DOC``. At import, a member or an export
two of them define fails naming it. Other slots import the account selection from here;
the sub-packages import it from ``_selection``, since this module imports them.
"""

from greenrobin_stocks._accounts import _history, _holdings, _records, _selection
from greenrobin_stocks._accounts._history import *  # noqa: F403
from greenrobin_stocks._accounts._holdings import *  # noqa: F403
from greenrobin_stocks._accounts._records import *  # noqa: F403
from greenrobin_stocks._accounts._selection import *  # noqa: F403
from greenrobin_stocks._accounts._selection import (
    ACCOUNT_NOUNS as ACCOUNT_NOUNS,
    AccountsAsked as AccountsAsked,
    account_of_read as account_of_read,
    account_url_number as account_url_number,
    account_url_segment as account_url_segment,
    asked_account_number as asked_account_number,
    check_account_number as check_account_number,
    checked_account_numbers as checked_account_numbers,
    default_entry as default_entry,
    entry_number as entry_number,
    list_account_entries as list_account_entries,
    listed_entries as listed_entries,
    not_an_account_url as not_an_account_url,
    read_accounts_asked as read_accounts_asked,
    resolve_account as resolve_account,
)
from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)

__all__: list[str] = []
__all__ += _selection.__all__
__all__ += _records.__all__
__all__ += _holdings.__all__
__all__ += _history.__all__

CLIENT_DOC = "\n\n".join(
    doc
    for doc in (
        _selection.CLIENT_DOC,
        _records.CLIENT_DOC,
        _holdings.CLIENT_DOC,
        _history.CLIENT_DOC,
    )
    if doc
)


class SyncMethods(
    _selection.SyncMethods, _records.SyncMethods, _holdings.SyncMethods, _history.SyncMethods
):
    """The account methods on ``Client``."""


class AsyncMethods(
    _selection.AsyncMethods, _records.AsyncMethods, _holdings.AsyncMethods, _history.AsyncMethods
):
    """The account methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; the slot keeps no state, so it does nothing.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods,
    SyncCore,
    [
        _selection.SyncMethods,
        # _records' own class composes its topics and holds no member, so its topics are checked.
        *_records.SyncMethods.__bases__,
        _holdings.SyncMethods,
        _history.SyncMethods,
    ],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [
        _selection.AsyncMethods,
        # _records' own class composes its topics and holds no member, so its topics are checked.
        *_records.AsyncMethods.__bases__,
        _holdings.AsyncMethods,
        _history.AsyncMethods,
    ],
)
check_exports(
    (sub.__name__, vars(sub), sub.__all__) for sub in (_selection, _records, _holdings, _history)
)
