"""The option orders package: option order placement, queries and cancels.

The slot adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition (``_clients.py``) and
the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

The slot is composed from its sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``: ``_history`` (order history, open orders, cancels and the shared
option-order vocabulary), ``_placement`` (single-leg placement) and ``_spreads`` (spreads).
This module is their only composition: the mixins derive from the sub-packages' in that
order, and ``__all__`` and ``CLIENT_DOC`` merge theirs in the same order. At import, a
member two sub-packages define, or one defines beside the core base, and a class two of them
export, fail naming it.

The option-order vocabulary is re-imported here from ``_history``, so that a module outside
this package imports it from ``greenrobin_stocks._option_orders``; the slot tests pin each
name on both paths. The sub-packages import it from
``greenrobin_stocks._option_orders._history`` instead, since this module imports them.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._option_orders import _history, _placement, _spreads

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._option_orders._history import *  # noqa: F403

# The package-private names are re-imported with a redundant alias, the form type checkers
# and ruff's F401 read as an explicit re-export.
from greenrobin_stocks._option_orders._history import (
    OPTION_ORDERS_URL as OPTION_ORDERS_URL,
)
from greenrobin_stocks._option_orders._history import (
    build_option_order as build_option_order,
)
from greenrobin_stocks._option_orders._history import (
    list_option_order_items as list_option_order_items,
)
from greenrobin_stocks._option_orders._history import (
    list_option_orders as list_option_orders,
)
from greenrobin_stocks._option_orders._history import (
    order_of_reply as order_of_reply,
)
from greenrobin_stocks._option_orders._history import (
    read_option_order as read_option_order,
)
from greenrobin_stocks._option_orders._placement import *  # noqa: F403
from greenrobin_stocks._option_orders._spreads import *  # noqa: F403

__all__: list[str] = []
__all__ += _history.__all__
__all__ += _placement.__all__
__all__ += _spreads.__all__

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = "\n\n".join(
    doc for doc in (_history.CLIENT_DOC, _placement.CLIENT_DOC, _spreads.CLIENT_DOC) if doc
)


class SyncMethods(_history.SyncMethods, _placement.SyncMethods, _spreads.SyncMethods):
    """The option-order methods on ``Client``."""


class AsyncMethods(_history.AsyncMethods, _placement.AsyncMethods, _spreads.AsyncMethods):
    """The option-order methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods, SyncCore, [_history.SyncMethods, _placement.SyncMethods, _spreads.SyncMethods]
)
check_members(
    AsyncMethods,
    AsyncCore,
    [_history.AsyncMethods, _placement.AsyncMethods, _spreads.AsyncMethods],
)
check_exports((sub.__name__, vars(sub), sub.__all__) for sub in (_history, _placement, _spreads))
