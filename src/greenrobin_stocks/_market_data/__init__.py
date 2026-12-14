"""The market data package: instrument, quote and other stock and market data lookups.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package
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

The slot is composed from three sub-packages, each with its own mixins and ``__all__``:
``_lookups`` (instrument and quote lookups), ``_company`` (company data) and ``_markets``
(markets). This module is the only place the three are composed: the mixins derive from the
three sub-packages' in that order, and ``__all__`` merges theirs in the same order. At
import, ``check_members`` fails on a member that two sub-packages define, or that one
defines beside the core base, and ``check_exports`` on a class that two of them export.

The shared layer ``_shared`` holds the lookup vocabulary, ``InstrumentRef`` and the batched
read, and imports none of the three sub-packages; ``_lookups`` re-exports its names, and
``_company`` imports the batched read and ``InstrumentRef`` from the layer itself. The
shared names and lookup operations that other slots use are re-imported here from
``_lookups``, and ``fundamentals_for_refs`` from ``_company``; other slots import them from
here rather than from a sub-package. The shared names no other slot uses, such as
``assemble`` and ``read_by_symbols``, aren't re-imported. No sub-package imports from this
module, since this module imports them.

``IncompleteResponseError`` is re-imported here from ``greenrobin_stocks._request``, which
defines and exports it, for the code whose import rules leave the request path out; other
code imports it from ``_request``.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._market_data import _company, _lookups, _markets

# Star imports and ``X as X`` re-imports are the forms a type checker follows, so each
# sub-package's exports and shared names come in through them.
from greenrobin_stocks._market_data._company import *  # noqa: F403
from greenrobin_stocks._market_data._company import (
    fundamentals_for_refs as fundamentals_for_refs,
)
from greenrobin_stocks._market_data._lookups import *  # noqa: F403
from greenrobin_stocks._market_data._lookups import (
    InstrumentRef as InstrumentRef,
)
from greenrobin_stocks._market_data._lookups import (
    NotFound as NotFound,
)
from greenrobin_stocks._market_data._lookups import (
    Symbols as Symbols,
)
from greenrobin_stocks._market_data._lookups import (
    check_instrument_id as check_instrument_id,
)
from greenrobin_stocks._market_data._lookups import (
    instrument_for_symbol as instrument_for_symbol,
)
from greenrobin_stocks._market_data._lookups import (
    instrument_id_for_symbol as instrument_id_for_symbol,
)
from greenrobin_stocks._market_data._lookups import (
    instrument_refs_for_symbols as instrument_refs_for_symbols,
)
from greenrobin_stocks._market_data._lookups import (
    instruments_for_ids as instruments_for_ids,
)
from greenrobin_stocks._market_data._lookups import (
    normalize_symbol as normalize_symbol,
)
from greenrobin_stocks._market_data._lookups import (
    normalize_symbols as normalize_symbols,
)
from greenrobin_stocks._market_data._lookups import (
    price_or_no_price as price_or_no_price,
)
from greenrobin_stocks._market_data._lookups import (
    quote_for_symbol as quote_for_symbol,
)
from greenrobin_stocks._market_data._lookups import (
    quotes_for_symbols as quotes_for_symbols,
)
from greenrobin_stocks._market_data._lookups import (
    select_price as select_price,
)
from greenrobin_stocks._market_data._lookups import (
    symbol_by_url as symbol_by_url,
)
from greenrobin_stocks._market_data._markets import *  # noqa: F403
from greenrobin_stocks._request import (
    IncompleteResponseError as IncompleteResponseError,
)

__all__: list[str] = []
__all__ += _lookups.__all__
__all__ += _company.__all__
__all__ += _markets.__all__

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(_lookups.SyncMethods, _company.SyncMethods, _markets.SyncMethods):
    """The market-data methods on ``Client``."""


class AsyncMethods(_lookups.AsyncMethods, _company.AsyncMethods, _markets.AsyncMethods):
    """The market-data methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    The slot keeps no state, so there is nothing to set up.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods, SyncCore, [_lookups.SyncMethods, _company.SyncMethods, _markets.SyncMethods]
)
check_members(
    AsyncMethods, AsyncCore, [_lookups.AsyncMethods, _company.AsyncMethods, _markets.AsyncMethods]
)
check_exports((sub.__name__, vars(sub), sub.__all__) for sub in (_lookups, _company, _markets))
