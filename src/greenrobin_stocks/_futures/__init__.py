"""The futures package (CAP-018): futures and event contracts (#84), a Could.

This slot adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

The slot is composed from two sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``: ``_reads`` (futures and event-contract reads, Scope 2) and ``_orders``
(orders and cancels, Scope 3). This module is their only composition: the mixins derive
from ``_reads``' then ``_orders``', and ``__all__`` and ``CLIENT_DOC`` merge theirs in the
same order. At import, a member both sub-packages define, or one defines beside the core
base, and a class both export, fail naming it.

Nothing is remembered: the construction hook is empty and the slot has no state.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._futures import _orders, _reads

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._futures._orders import *  # noqa: F403
from greenrobin_stocks._futures._reads import *  # noqa: F403

__all__: list[str] = []
__all__ += _reads.__all__
__all__ += _orders.__all__

# Added to both clients' docstrings, in slot order.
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
