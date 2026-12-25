"""The options slot: option chains, instruments, market data, positions, events and history.

It composes its sub-packages ``_lookups``, ``_quotes`` and ``_positions``, in that order, into
the slot names ``greenrobin_stocks._core.seam`` describes: ``SyncMethods``, ``AsyncMethods``,
``__all__``, ``construct`` and ``CLIENT_DOC``. Other slots import the option lookups from here;
``_quotes`` and ``_positions`` import them from ``_lookups``: this module imports those two, so
their importing it would be a cycle.

A ``Raises:`` entry in this package's routines that reads "As ``f``", "As ``f`` or ``g``" or
"also as ``f``" means the exception comes from the routine named, or from the step named, such
as "the lookup", for the reasons its own ``Raises:`` entry gives.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._options import _lookups, _positions, _quotes
from greenrobin_stocks._options._lookups import *  # noqa: F403
from greenrobin_stocks._options._lookups import (
    INDEX_SYMBOLS as INDEX_SYMBOLS,
    CheckedContract as CheckedContract,
    FoundOption as FoundOption,
    chain_for_symbol as chain_for_symbol,
    check_contract as check_contract,
    find_contract as find_contract,
    index_chain_ids as index_chain_ids,
    is_active as is_active,
    is_index_symbol as is_index_symbol,
    option_for_contract as option_for_contract,
    option_for_order_by_id as option_for_order_by_id,
    tradable_options as tradable_options,
)
from greenrobin_stocks._options._positions import *  # noqa: F403
from greenrobin_stocks._options._quotes import *  # noqa: F403

__all__: list[str] = []
__all__ += _lookups.__all__
__all__ += _quotes.__all__
__all__ += _positions.__all__

CLIENT_DOC = ""


class SyncMethods(_lookups.SyncMethods, _quotes.SyncMethods, _positions.SyncMethods):
    """The option-data methods on ``Client``."""


class AsyncMethods(_lookups.AsyncMethods, _quotes.AsyncMethods, _positions.AsyncMethods):
    """The option-data methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods, SyncCore, [_lookups.SyncMethods, _quotes.SyncMethods, _positions.SyncMethods]
)
check_members(
    AsyncMethods, AsyncCore, [_lookups.AsyncMethods, _quotes.AsyncMethods, _positions.AsyncMethods]
)
check_exports((sub.__name__, vars(sub), sub.__all__) for sub in (_lookups, _quotes, _positions))
