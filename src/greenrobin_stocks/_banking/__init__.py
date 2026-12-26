"""The banking slot: linked bank accounts, transfers and the account's activity reads.

It fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states, merging its sub-packages'
own in one order: ``_transfers``, ``_internal_transfers``, ``_bank_reads``, ``_activity``, after
``_bank_records``' exports. At import, a member two sub-packages define, or one defines beside
the core base, and a class two parts export, fail naming it.

A sub-package may import ``_bank_records`` (the shared records, checks and URLs) and
``_paged_read``, never a sibling sub-package or this module, which imports them.
"""

from greenrobin_stocks._banking import (
    _activity,
    _bank_reads,
    _bank_records,
    _internal_transfers,
    _transfers,
)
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
