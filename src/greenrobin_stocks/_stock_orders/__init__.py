"""The stock orders package: stock order placement, queries and cancels.

This package adds stock orders to ``Client``, ``AsyncClient`` and the package exports, and is
the only place that does. It fills the slot names ``SyncMethods``, ``AsyncMethods``,
``__all__``, ``construct`` and ``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam``
states.

The slot is composed from its sub-packages, each with its own mixins, ``__all__`` and
``CLIENT_DOC``. This module is their only composition: the mixins derive from the
sub-packages', and ``__all__`` and ``CLIENT_DOC`` merge theirs, in one order. At import, a
member two sub-packages define, or one defines beside the core base, and a class two of them
export, fail naming it.

The sub-packages import the stock-order vocabulary from
``greenrobin_stocks._stock_orders._history``, not from here, since this module imports them.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._stock_orders import _cancels, _history, _placement, _tax_lots
from greenrobin_stocks._stock_orders._cancels import *  # noqa: F403
from greenrobin_stocks._stock_orders._history import *  # noqa: F403
from greenrobin_stocks._stock_orders._history import ORDERS_URL as ORDERS_URL
from greenrobin_stocks._stock_orders._history import (
    list_order_items as list_order_items,
)
from greenrobin_stocks._stock_orders._placement import *  # noqa: F403
from greenrobin_stocks._stock_orders._tax_lots import *  # noqa: F403

__all__: list[str] = []
__all__ += _history.__all__
__all__ += _cancels.__all__
__all__ += _placement.__all__
__all__ += _tax_lots.__all__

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
