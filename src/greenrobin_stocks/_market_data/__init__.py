"""The market data package: instrument, quote and other stock and market data lookups.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It fills
the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and ``CLIENT_DOC``
by the contract ``greenrobin_stocks._core.seam`` states.

The slot is composed from sub-packages, each with its own mixins and ``__all__``:
``_lookups`` (instrument and quote lookups), ``_company`` (company data) and ``_markets``
(markets). This module is the only place they are composed: the mixins derive from the
sub-packages' in that order, and ``__all__`` merges theirs in the same order. At
import, ``check_members`` fails on a member that two sub-packages define, or that one
defines beside the core base, and ``check_exports`` on a class that two of them export.

The shared layer ``_shared`` holds the lookup vocabulary, ``InstrumentRef`` and the batched
read, and imports none of ``_lookups``, ``_company`` and ``_markets``; ``_lookups`` re-exports
the classes of it that the slot exports, and ``_company`` imports its names from the layer
itself. The shared names that other slots use are re-imported here from ``_shared``, the lookup
operations from ``_lookups``, and ``fundamentals_for_refs`` and the historicals ``Interval``,
``INTERVALS``, ``HistoricalsRule`` and ``check_historicals_arguments`` from ``_company``; other
slots import them from here rather than from a sub-package. The shared names no other slot
uses, such as ``assemble`` and ``read_by_symbols``, aren't re-imported. No sub-package imports
from this module, since this module imports them.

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
from greenrobin_stocks._market_data._company import *  # noqa: F403
from greenrobin_stocks._market_data._company import (
    INTERVALS as INTERVALS,
)
from greenrobin_stocks._market_data._company import (
    HistoricalsRule as HistoricalsRule,
)
from greenrobin_stocks._market_data._company import (
    Interval as Interval,
)
from greenrobin_stocks._market_data._company import (
    check_historicals_arguments as check_historicals_arguments,
)
from greenrobin_stocks._market_data._company import (
    fundamentals_for_refs as fundamentals_for_refs,
)
from greenrobin_stocks._market_data._lookups import *  # noqa: F403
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
from greenrobin_stocks._market_data._shared import (
    InstrumentRef as InstrumentRef,
)
from greenrobin_stocks._market_data._shared import (
    NotFound as NotFound,
)
from greenrobin_stocks._market_data._shared import (
    Symbols as Symbols,
)
from greenrobin_stocks._market_data._shared import (
    normalize_symbol as normalize_symbol,
)
from greenrobin_stocks._market_data._shared import (
    normalize_symbols as normalize_symbols,
)
from greenrobin_stocks._request import (
    IncompleteResponseError as IncompleteResponseError,
)

__all__: list[str] = []
__all__ += _lookups.__all__
__all__ += _company.__all__
__all__ += _markets.__all__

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
