"""The option orders slot: history, open orders, cancels, single-leg placement and spreads.

It fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states, merging its sub-packages'
own in one order: ``_history``, ``_cancels``, ``_placement``, ``_spreads``. At import, a member two
sub-packages define, or one defines beside the core base, and a class two of them export, fail
naming it.

A module outside this package imports the option-order vocabulary from here; the sub-packages
import it from ``greenrobin_stocks._option_orders._history``, since this module imports them.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._option_orders import _cancels, _history, _placement, _spreads
from greenrobin_stocks._option_orders._cancels import *  # noqa: F403
from greenrobin_stocks._option_orders._history import *  # noqa: F403
from greenrobin_stocks._option_orders._history import (
    OPTION_ORDERS_URL as OPTION_ORDERS_URL,
    list_option_order_items as list_option_order_items,
)
from greenrobin_stocks._option_orders._placement import *  # noqa: F403
from greenrobin_stocks._option_orders._spreads import *  # noqa: F403

__all__: list[str] = []
__all__ += _history.__all__
__all__ += _cancels.__all__
__all__ += _placement.__all__
__all__ += _spreads.__all__

CLIENT_DOC = "\n\n".join(
    doc
    for doc in (
        _history.CLIENT_DOC,
        _cancels.CLIENT_DOC,
        _placement.CLIENT_DOC,
        _spreads.CLIENT_DOC,
    )
    if doc
)


class SyncMethods(
    _history.SyncMethods, _cancels.SyncMethods, _placement.SyncMethods, _spreads.SyncMethods
):
    """The option-order methods on ``Client``."""


class AsyncMethods(
    _history.AsyncMethods, _cancels.AsyncMethods, _placement.AsyncMethods, _spreads.AsyncMethods
):
    """The option-order methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods,
    SyncCore,
    [_history.SyncMethods, _cancels.SyncMethods, _placement.SyncMethods, _spreads.SyncMethods],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [_history.AsyncMethods, _cancels.AsyncMethods, _placement.AsyncMethods, _spreads.AsyncMethods],
)
check_exports(
    (sub.__name__, vars(sub), sub.__all__) for sub in (_history, _cancels, _placement, _spreads)
)
