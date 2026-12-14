"""The options package: option chains, instruments, market data, positions, events and history.

The slot adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the names every slot has, which the composition (``_clients.py``) and the
package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

The slot is composed from sub-packages, each with its own mixins and ``__all__``:
``_lookups`` (option chain and option lookups and the shared vocabulary), ``_quotes``
(option market data and finders) and ``_positions`` (option positions, option events and
price history).
This module is their only composition: the mixins derive from the sub-packages' in that
order, and ``__all__`` merges theirs in the same order. At import, a member two
sub-packages define, or one defines beside the core base, and a class two of them export,
fail naming it.

A ``Raises:`` entry in this package's routines that reads "As ``f``", "As ``f`` or ``g``"
or "also as ``f``" points to the routines it names, or to a step its docstring names,
such as "the lookup": the exception comes from that routine or step, for the reasons its
own ``Raises:`` entry gives.

Other slots import the option operations, and the contract check and search core the
option orders build on, from this package, which re-imports them from ``_lookups``.
``_quotes`` and ``_positions`` import them from ``_lookups`` directly, since this module
imports those two, and their importing this module would be a cycle.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._options import _lookups, _positions, _quotes

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._options._lookups import *  # noqa: F403

# The operations are re-imported with a redundant alias, the form type checkers and ruff's
# F401 read as an explicit re-export.
from greenrobin_stocks._options._lookups import (
    INDEX_SYMBOLS as INDEX_SYMBOLS,
)
from greenrobin_stocks._options._lookups import (
    CheckedContract as CheckedContract,
)
from greenrobin_stocks._options._lookups import (
    FoundOption as FoundOption,
)
from greenrobin_stocks._options._lookups import (
    chain_for_symbol as chain_for_symbol,
)
from greenrobin_stocks._options._lookups import (
    check_contract as check_contract,
)
from greenrobin_stocks._options._lookups import (
    find_contract as find_contract,
)
from greenrobin_stocks._options._lookups import (
    index_chain_ids as index_chain_ids,
)
from greenrobin_stocks._options._lookups import (
    is_active as is_active,
)
from greenrobin_stocks._options._lookups import (
    is_index_symbol as is_index_symbol,
)
from greenrobin_stocks._options._lookups import (
    option_for_contract as option_for_contract,
)
from greenrobin_stocks._options._lookups import (
    option_for_order_by_id as option_for_order_by_id,
)
from greenrobin_stocks._options._lookups import (
    tradable_options as tradable_options,
)
from greenrobin_stocks._options._positions import *  # noqa: F403
from greenrobin_stocks._options._quotes import *  # noqa: F403

__all__: list[str] = []
__all__ += _lookups.__all__
__all__ += _quotes.__all__
__all__ += _positions.__all__

# Added to both clients' docstrings, in slot order.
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
