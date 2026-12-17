"""Option chain and option lookups, and the vocabulary the slot shares.

This sub-package holds the lookup methods of ``SyncMethods`` and ``AsyncMethods``, their
models and exceptions, and the names every option lookup shares: the input rules, the
chain reference and pick, the search and its match rule, the endpoints, and the
operations other areas call.

Modules inside this sub-package import their sibling modules directly, since the package
imports them. Where ``_quotes``, ``_positions`` and the other slots import these names from
is set in the ``greenrobin_stocks._options`` docstring. Only the classes in ``__all__`` are
exported from the package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._options._lookups.by_id import (
    option_for_id as option_for_id,
    option_for_order_by_id as option_for_order_by_id,
)
from greenrobin_stocks._options._lookups.chains import (
    chain_for_symbol as chain_for_symbol,
    pick_chain as pick_chain,
)
from greenrobin_stocks._options._lookups.checks import (
    CheckedContract as CheckedContract,
    OptionFilters as OptionFilters,
    OptionType as OptionType,
    check_contract as check_contract,
    check_filters as check_filters,
    led_by as led_by,
    refuse_none as refuse_none,
)
from greenrobin_stocks._options._lookups.errors import (
    AmbiguousOptionError as AmbiguousOptionError,
    InactiveOptionError as InactiveOptionError,
    NoTradableChainError as NoTradableChainError,
    OptionNotFoundError as OptionNotFoundError,
    no_market_data as no_market_data,
)
from greenrobin_stocks._options._lookups.indexes import (
    INDEX_SYMBOLS as INDEX_SYMBOLS,
    index_chain_ids as index_chain_ids,
    is_index_symbol as is_index_symbol,
)
from greenrobin_stocks._options._lookups.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._options._lookups.models import (
    ChainRef as ChainRef,
    FoundOption as FoundOption,
    OptionChain as OptionChain,
    OptionChainUnderlying as OptionChainUnderlying,
    OptionInstrument as OptionInstrument,
    OptionTickSchedule as OptionTickSchedule,
)
from greenrobin_stocks._options._lookups.search import (
    find_contract as find_contract,
    fits as fits,
    is_active as is_active,
    option_for_contract as option_for_contract,
    search_symbol as search_symbol,
    tradable_options as tradable_options,
    was_asked as was_asked,
)
from greenrobin_stocks._options._lookups.tickers import marker_if_unknown as marker_if_unknown
from greenrobin_stocks._options._lookups.urls import (
    OPTION_CHAINS as OPTION_CHAINS,
    OPTION_INSTRUMENTS as OPTION_INSTRUMENTS,
    option_instrument_url as option_instrument_url,
)

# Ordered, not sorted: the models, then the exceptions.
__all__: list[str] = [  # noqa: RUF022
    "OptionChain",
    "OptionChainUnderlying",
    "OptionTickSchedule",
    "OptionInstrument",
    "NoTradableChainError",
    "OptionNotFoundError",
    "AmbiguousOptionError",
    "InactiveOptionError",
]
