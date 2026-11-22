"""Instrument and quote lookups, and the vocabulary the slot shares.

This sub-package holds the lookup methods of ``SyncMethods`` and ``AsyncMethods``, their
models, and the names every lookup shares: the markers ``UnknownSymbol``, ``NotFound`` and
``InstrumentRef``, the exception ``UnknownSymbolError``, the symbol input rules, the URL
and id checks, the batched assembly, and the operations other areas call.
``IncompleteResponseError``, which the lookups raise, is defined and exported by
``greenrobin_stocks._request``; it is re-imported here and in the slot root.

``_company`` and ``_markets`` import these names from here; every other slot imports them
from ``greenrobin_stocks._market_data``, which re-imports them. Only the classes in
``__all__`` are exported from the package.
"""

from greenrobin_stocks._market_data._lookups.assembly import MismatchError as MismatchError
from greenrobin_stocks._market_data._lookups.assembly import assemble as assemble
from greenrobin_stocks._market_data._lookups.assembly import read_by_symbols as read_by_symbols
from greenrobin_stocks._market_data._lookups.assembly import record_symbol as record_symbol
from greenrobin_stocks._market_data._lookups.checks import (
    check_instrument_id as check_instrument_id,
)
from greenrobin_stocks._market_data._lookups.checks import (
    check_instrument_url as check_instrument_url,
)
from greenrobin_stocks._market_data._lookups.checks import (
    instrument_id_of_url as instrument_id_of_url,
)
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_for_symbol as instrument_for_symbol,
)
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_id_for_symbol as instrument_id_for_symbol,
)
from greenrobin_stocks._market_data._lookups.instruments import (
    instruments_for_ids as instruments_for_ids,
)
from greenrobin_stocks._market_data._lookups.instruments import (
    instruments_for_urls as instruments_for_urls,
)
from greenrobin_stocks._market_data._lookups.instruments import symbol_by_url as symbol_by_url
from greenrobin_stocks._market_data._lookups.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._market_data._lookups.methods import SyncMethods as SyncMethods
from greenrobin_stocks._market_data._lookups.models import Pricebook as Pricebook
from greenrobin_stocks._market_data._lookups.models import PricebookLevel as PricebookLevel
from greenrobin_stocks._market_data._lookups.models import PricebookPrice as PricebookPrice
from greenrobin_stocks._market_data._lookups.models import StockInstrument as StockInstrument
from greenrobin_stocks._market_data._lookups.models import StockQuote as StockQuote
from greenrobin_stocks._market_data._lookups.quotes import (
    instrument_refs_for_symbols as instrument_refs_for_symbols,
)
from greenrobin_stocks._market_data._lookups.quotes import (
    latest_price_for_symbol as latest_price_for_symbol,
)
from greenrobin_stocks._market_data._lookups.quotes import quote_for_symbol as quote_for_symbol
from greenrobin_stocks._market_data._lookups.quotes import quotes_for_ids as quotes_for_ids
from greenrobin_stocks._market_data._lookups.quotes import (
    quotes_for_symbols as quotes_for_symbols,
)
from greenrobin_stocks._market_data._lookups.quotes import select_price as select_price
from greenrobin_stocks._market_data._lookups.vocabulary import InstrumentRef as InstrumentRef
from greenrobin_stocks._market_data._lookups.vocabulary import NotFound as NotFound
from greenrobin_stocks._market_data._lookups.vocabulary import Symbols as Symbols
from greenrobin_stocks._market_data._lookups.vocabulary import UnknownSymbol as UnknownSymbol
from greenrobin_stocks._market_data._lookups.vocabulary import (
    UnknownSymbolError as UnknownSymbolError,
)
from greenrobin_stocks._market_data._lookups.vocabulary import (
    normalize_symbol as normalize_symbol,
)
from greenrobin_stocks._market_data._lookups.vocabulary import (
    normalize_symbols as normalize_symbols,
)

# Defined and exported by the request path; re-imported for the areas that import it here.
from greenrobin_stocks._request import IncompleteResponseError as IncompleteResponseError

# Ordered, not sorted: the models, then the marker, then the exception.
__all__: list[str] = [  # noqa: RUF022
    "StockInstrument",
    "StockQuote",
    "Pricebook",
    "PricebookLevel",
    "PricebookPrice",
    "UnknownSymbol",
    "UnknownSymbolError",
]
