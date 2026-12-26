"""The market data slot: instrument and quote lookups, company data and markets.

It fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states, merging its sub-packages'
own in one order: ``_lookups``, ``_company``, ``_markets``. At import, a member two sub-packages
define, or one defines beside the core base, and a class two of them export, fail naming it.

The names other slots use are re-imported here, and other slots import them from here, not from
a sub-package; no sub-package imports from this module, since this module imports them.
``IncompleteResponseError`` is re-imported from ``greenrobin_stocks._request`` for the code
whose import rules leave the request path out.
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
    HistoricalsRule as HistoricalsRule,
    Interval as Interval,
    check_historicals_arguments as check_historicals_arguments,
    fundamentals_for_refs as fundamentals_for_refs,
)
from greenrobin_stocks._market_data._lookups import *  # noqa: F403
from greenrobin_stocks._market_data._lookups import (
    check_instrument_id as check_instrument_id,
    check_instrument_url as check_instrument_url,
    instrument_for_symbol as instrument_for_symbol,
    instrument_id_for_symbol as instrument_id_for_symbol,
    instrument_refs_for_symbols as instrument_refs_for_symbols,
    instruments_for_ids as instruments_for_ids,
    price_or_no_price as price_or_no_price,
    quote_for_symbol as quote_for_symbol,
    quotes_for_symbols as quotes_for_symbols,
    select_price as select_price,
    symbol_by_url as symbol_by_url,
)
from greenrobin_stocks._market_data._markets import *  # noqa: F403
from greenrobin_stocks._market_data._shared import (
    InstrumentRef as InstrumentRef,
    NotFound as NotFound,
    Symbols as Symbols,
    id_list as id_list,
    normalize_symbol as normalize_symbol,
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
