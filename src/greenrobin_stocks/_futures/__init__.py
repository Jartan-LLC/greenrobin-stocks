"""The futures slot: futures and event-contract reads, and the futures cancel.

It composes its sub-packages ``_reads`` and ``_orders``, in that order, into the slot names
``greenrobin_stocks._core.seam`` describes: ``SyncMethods``, ``AsyncMethods``, ``__all__``,
``construct`` and ``CLIENT_DOC``.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._futures import _orders, _reads
from greenrobin_stocks._futures._orders import *  # noqa: F403
from greenrobin_stocks._futures._reads import *  # noqa: F403

__all__: list[str] = []
__all__ += _reads.__all__
__all__ += _orders.__all__

CLIENT_DOC = "\n\n".join(doc for doc in (_reads.CLIENT_DOC, _orders.CLIENT_DOC) if doc)


class SyncMethods(_reads.SyncMethods, _orders.SyncMethods):
    """The futures methods on ``Client``."""


class AsyncMethods(_reads.AsyncMethods, _orders.AsyncMethods):
    """The futures methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(SyncMethods, SyncCore, [_reads.SyncMethods, _orders.SyncMethods])
check_members(AsyncMethods, AsyncCore, [_reads.AsyncMethods, _orders.AsyncMethods])
check_exports((sub.__name__, vars(sub), sub.__all__) for sub in (_reads, _orders))
