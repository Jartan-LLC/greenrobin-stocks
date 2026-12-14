"""The accounts package: profiles, positions, portfolio, holdings and the other account reads.

The accounts area adds to ``Client``, ``AsyncClient`` and the package exports from this
package only. It fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

The slot is composed from its sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``: ``_selection`` (account listing and the default account), ``_records``
(account records), ``_holdings`` (holdings) and ``_history`` (portfolio history). This
module is their only composition: the mixins derive from the sub-packages' in that order,
``__all__`` merges theirs and ``CLIENT_DOC`` joins theirs in the same order. At import, a
member two sub-packages define, or one defines beside the core base, and a class two of
them export, fail naming it.

Other slots import the account selection from here, where it is re-imported from
``_selection``, and the order-id check, re-imported from ``_records``. The sub-packages import
the selection from ``greenrobin_stocks._accounts._selection`` instead, since this module
imports them.
"""

from greenrobin_stocks._accounts import _history, _holdings, _records, _selection

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._accounts._history import *  # noqa: F403
from greenrobin_stocks._accounts._holdings import *  # noqa: F403
from greenrobin_stocks._accounts._records import *  # noqa: F403
from greenrobin_stocks._accounts._records import check_order_id as check_order_id
from greenrobin_stocks._accounts._selection import *  # noqa: F403

# The package-private names are re-imported with a redundant alias, the form type checkers
# and ruff's F401 read as an explicit re-export.
from greenrobin_stocks._accounts._selection import ACCOUNT_NOUNS as ACCOUNT_NOUNS
from greenrobin_stocks._accounts._selection import AccountsAsked as AccountsAsked
from greenrobin_stocks._accounts._selection import account_of_read as account_of_read
from greenrobin_stocks._accounts._selection import (
    account_url_number as account_url_number,
)
from greenrobin_stocks._accounts._selection import (
    account_url_segment as account_url_segment,
)
from greenrobin_stocks._accounts._selection import (
    asked_account_number as asked_account_number,
)
from greenrobin_stocks._accounts._selection import (
    check_account_number as check_account_number,
)
from greenrobin_stocks._accounts._selection import (
    checked_account_numbers as checked_account_numbers,
)
from greenrobin_stocks._accounts._selection import default_entry as default_entry
from greenrobin_stocks._accounts._selection import entry_number as entry_number
from greenrobin_stocks._accounts._selection import (
    list_account_entries as list_account_entries,
)
from greenrobin_stocks._accounts._selection import listed_entries as listed_entries
from greenrobin_stocks._accounts._selection import (
    not_an_account_url as not_an_account_url,
)
from greenrobin_stocks._accounts._selection import (
    read_accounts_asked as read_accounts_asked,
)
from greenrobin_stocks._accounts._selection import (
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

# Added to both clients' docstrings, in slot order.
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
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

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
