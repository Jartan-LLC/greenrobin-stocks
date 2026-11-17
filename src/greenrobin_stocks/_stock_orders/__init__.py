"""The stock orders package: stock order placement, queries and cancels.

Stock orders add to ``Client``, ``AsyncClient`` and the package exports from this package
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

The slot is composed from four sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``: ``_history`` (order history and the shared stock-order vocabulary),
``_cancels`` (open orders and cancels), ``_placement`` (placement) and ``_tax_lots``
(tax-lot sells). This module is their only composition:
the mixins derive from the four sub-packages' in that order, and ``__all__`` and
``CLIENT_DOC`` merge theirs in the same order. At import, a member two sub-packages define,
or one defines beside the core base, and a class two of them export, fail naming it.

Nothing is remembered: the construction hook is empty and the slot has no state.

Other slots import the stock-order vocabulary from here, where it is re-imported from
``_history``. The sub-packages import it from ``greenrobin_stocks._stock_orders._history``
instead, since this module imports them.
"""

# The package-private names are re-imported with a redundant alias, the form type checkers
# and ruff's F401 read as an explicit re-export.

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._stock_orders import _cancels, _history, _placement, _tax_lots

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._stock_orders._cancels import *  # noqa: F403
from greenrobin_stocks._stock_orders._history import *  # noqa: F403
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL as ORDERS_URL,
)
from greenrobin_stocks._stock_orders._history import (
    build_stock_order as build_stock_order,
)
from greenrobin_stocks._stock_orders._history import (
    check_order_id as check_order_id,
)
from greenrobin_stocks._stock_orders._history import (
    list_stock_orders as list_stock_orders,
)
from greenrobin_stocks._stock_orders._history import (
    read_stock_order as read_stock_order,
)
from greenrobin_stocks._stock_orders._placement import *  # noqa: F403
from greenrobin_stocks._stock_orders._tax_lots import *  # noqa: F403

__all__: list[str] = []
__all__ += _history.__all__
__all__ += _cancels.__all__
__all__ += _placement.__all__
__all__ += _tax_lots.__all__

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = "\n\n".join(
    doc
    for doc in (
        _history.CLIENT_DOC,
        _cancels.CLIENT_DOC,
        _placement.CLIENT_DOC,
        _tax_lots.CLIENT_DOC,
    )
    if doc
)


class SyncMethods(
    _history.SyncMethods, _cancels.SyncMethods, _placement.SyncMethods, _tax_lots.SyncMethods
):
    """The stock-order methods on ``Client``."""


class AsyncMethods(
    _history.AsyncMethods, _cancels.AsyncMethods, _placement.AsyncMethods, _tax_lots.AsyncMethods
):
    """The stock-order methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods,
    SyncCore,
    [_history.SyncMethods, _cancels.SyncMethods, _placement.SyncMethods, _tax_lots.SyncMethods],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [
        _history.AsyncMethods,
        _cancels.AsyncMethods,
        _placement.AsyncMethods,
        _tax_lots.AsyncMethods,
    ],
)
check_exports(
    (sub.__name__, vars(sub), sub.__all__) for sub in (_history, _cancels, _placement, _tax_lots)
)
