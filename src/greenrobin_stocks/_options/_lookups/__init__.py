"""Option chain and option lookups, and the vocabulary the slot shares.

This sub-package holds the lookup methods of ``SyncMethods`` and ``AsyncMethods``, their
models and exceptions, and the names every option lookup shares: the input rules, the
chain reference, resolver and pick, the search and its match rule, the endpoints, and the
operations other areas call.

``_quotes``, ``_positions`` and later modules of this sub-package import these names from
here; every other slot imports the operations from ``greenrobin_stocks._options``, which
re-imports them. Only the classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._options._lookups.by_id import option_for_id as option_for_id
from greenrobin_stocks._options._lookups.chains import chain_for_symbol as chain_for_symbol
from greenrobin_stocks._options._lookups.chains import (
    chain_id_for_symbol as chain_id_for_symbol,
)
from greenrobin_stocks._options._lookups.chains import pick_chain as pick_chain
from greenrobin_stocks._options._lookups.chains import resolve_chains as resolve_chains
from greenrobin_stocks._options._lookups.checks import CheckedContract as CheckedContract
from greenrobin_stocks._options._lookups.checks import OptionFilters as OptionFilters
from greenrobin_stocks._options._lookups.checks import check_contract as check_contract
from greenrobin_stocks._options._lookups.checks import check_filters as check_filters
from greenrobin_stocks._options._lookups.checks import read_date as read_date
from greenrobin_stocks._options._lookups.errors import (
    AmbiguousOptionError as AmbiguousOptionError,
)
from greenrobin_stocks._options._lookups.errors import (
    NoTradableChainError as NoTradableChainError,
)
from greenrobin_stocks._options._lookups.errors import OptionNotFoundError as OptionNotFoundError
from greenrobin_stocks._options._lookups.indexes import index_chain_ids as index_chain_ids
from greenrobin_stocks._options._lookups.indexes import is_index_symbol as is_index_symbol
from greenrobin_stocks._options._lookups.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._options._lookups.methods import SyncMethods as SyncMethods
from greenrobin_stocks._options._lookups.models import ChainRef as ChainRef
from greenrobin_stocks._options._lookups.models import OptionChain as OptionChain
from greenrobin_stocks._options._lookups.models import (
    OptionChainUnderlying as OptionChainUnderlying,
)
from greenrobin_stocks._options._lookups.models import OptionInstrument as OptionInstrument
from greenrobin_stocks._options._lookups.models import OptionTickSchedule as OptionTickSchedule
from greenrobin_stocks._options._lookups.search import find_contract as find_contract
from greenrobin_stocks._options._lookups.search import fits as fits
from greenrobin_stocks._options._lookups.search import matches as matches
from greenrobin_stocks._options._lookups.search import option_for_contract as option_for_contract
from greenrobin_stocks._options._lookups.search import (
    option_id_for_contract as option_id_for_contract,
)
from greenrobin_stocks._options._lookups.search import search_options as search_options
from greenrobin_stocks._options._lookups.search import search_symbol as search_symbol
from greenrobin_stocks._options._lookups.search import tradable_options as tradable_options
from greenrobin_stocks._options._lookups.urls import OPTION_CHAINS as OPTION_CHAINS
from greenrobin_stocks._options._lookups.urls import OPTION_INSTRUMENTS as OPTION_INSTRUMENTS
from greenrobin_stocks._options._lookups.urls import (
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
]
