"""The banking package: linked bank accounts, transfers and the account's activity reads.

The banking area adds to ``Client``, ``AsyncClient`` and the package exports from this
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

The slot is composed from sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``, around the shared records of ``_bank_records``: ``_transfers`` (deposits,
withdrawals and unlinking), ``_internal_transfers`` (cash moved between the login's own
accounts), ``_bank_reads`` (bank accounts and transfer history) and ``_activity`` (activity
reads). This module is their only composition: the mixins derive from the sub-packages' in
that order, ``__all__`` merges ``_bank_records``' and theirs in the same order, and
``CLIENT_DOC`` joins their non-empty sections. At import, a member two sub-packages define,
or one defines beside the core base, and a class two parts export, fail naming it.

A sub-package may import ``_bank_records`` (the shared records, checks and URLs) and
``_paged_read`` (the paged read), never a sibling sub-package, and never this module, which
imports it; this composition isn't a sub-package's to edit. Each sub-package's two mixins
hold the same methods with the same docstrings, and nothing else.

Nothing is remembered: the construction hook is empty and the slot has no state.
"""

from greenrobin_stocks._banking import (
    _activity,
    _bank_reads,
    _bank_records,
    _internal_transfers,
    _transfers,
)

# Each part's exports, through these star imports (F403) and the merges below: static forms
# a type checker reads.
from greenrobin_stocks._banking._activity import *  # noqa: F403
from greenrobin_stocks._banking._bank_reads import *  # noqa: F403
from greenrobin_stocks._banking._bank_records import *  # noqa: F403
from greenrobin_stocks._banking._internal_transfers import *  # noqa: F403
from greenrobin_stocks._banking._transfers import *  # noqa: F403
from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)

__all__: list[str] = []
__all__ += _bank_records.__all__
__all__ += _transfers.__all__
__all__ += _internal_transfers.__all__
__all__ += _bank_reads.__all__
__all__ += _activity.__all__

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = "\n\n".join(
    doc
    for doc in (
        _transfers.CLIENT_DOC,
        _internal_transfers.CLIENT_DOC,
        _bank_reads.CLIENT_DOC,
        _activity.CLIENT_DOC,
    )
    if doc
)


class SyncMethods(
    _transfers.SyncMethods,
    _internal_transfers.SyncMethods,
    _bank_reads.SyncMethods,
    _activity.SyncMethods,
):
    """The banking methods on ``Client``."""


class AsyncMethods(
    _transfers.AsyncMethods,
    _internal_transfers.AsyncMethods,
    _bank_reads.AsyncMethods,
    _activity.AsyncMethods,
):
    """The banking methods on ``AsyncClient``, as coroutines."""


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
        _transfers.SyncMethods,
        _internal_transfers.SyncMethods,
        _bank_reads.SyncMethods,
        _activity.SyncMethods,
    ],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [
        _transfers.AsyncMethods,
        _internal_transfers.AsyncMethods,
        _bank_reads.AsyncMethods,
        _activity.AsyncMethods,
    ],
)
check_exports(
    (part.__name__, vars(part), part.__all__)
    for part in (_bank_records, _transfers, _internal_transfers, _bank_reads, _activity)
)
