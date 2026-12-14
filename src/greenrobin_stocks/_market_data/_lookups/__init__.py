"""Instrument and quote lookups, and the vocabulary the slot shares.

This sub-package holds the lookup methods of ``SyncMethods`` and ``AsyncMethods``, their
models, the URL and id checks, and the operations other areas call. It re-exports, from the
shared layer ``_shared``, the names every lookup shares: the markers ``UnknownSymbol``,
``NoPrice`` and ``NotFound``, the record ``InstrumentRef``, the exception
``UnknownSymbolError``, the symbol input rules and the batched assembly. Only the classes in
``__all__`` are exported from the package; the slot root's docstring says which code imports
the other names, and from where.
"""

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
from greenrobin_stocks._market_data._lookups.instruments import symbol_by_url as symbol_by_url
from greenrobin_stocks._market_data._lookups.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._market_data._lookups.methods import SyncMethods as SyncMethods
from greenrobin_stocks._market_data._lookups.models import Pricebook as Pricebook
from greenrobin_stocks._market_data._lookups.models import PricebookLevel as PricebookLevel
from greenrobin_stocks._market_data._lookups.models import PricebookPrice as PricebookPrice
from greenrobin_stocks._market_data._lookups.models import StockInstrument as StockInstrument
from greenrobin_stocks._market_data._lookups.models import (
    StockInstrumentTradability as StockInstrumentTradability,
)
from greenrobin_stocks._market_data._lookups.models import StockQuote as StockQuote
from greenrobin_stocks._market_data._lookups.quotes import (
    instrument_refs_for_symbols as instrument_refs_for_symbols,
)
from greenrobin_stocks._market_data._lookups.quotes import (
    price_or_no_price as price_or_no_price,
)
from greenrobin_stocks._market_data._lookups.quotes import quote_for_symbol as quote_for_symbol
from greenrobin_stocks._market_data._lookups.quotes import (
    quotes_for_symbols as quotes_for_symbols,
)
from greenrobin_stocks._market_data._lookups.quotes import select_price as select_price
from greenrobin_stocks._market_data._shared import InstrumentRef as InstrumentRef
from greenrobin_stocks._market_data._shared import NoPrice as NoPrice
from greenrobin_stocks._market_data._shared import NotFound as NotFound
from greenrobin_stocks._market_data._shared import Symbols as Symbols
from greenrobin_stocks._market_data._shared import UnknownSymbol as UnknownSymbol
from greenrobin_stocks._market_data._shared import UnknownSymbolError as UnknownSymbolError
from greenrobin_stocks._market_data._shared import assemble as assemble
from greenrobin_stocks._market_data._shared import normalize_symbol as normalize_symbol
from greenrobin_stocks._market_data._shared import normalize_symbols as normalize_symbols
from greenrobin_stocks._market_data._shared import read_by_symbols as read_by_symbols
from greenrobin_stocks._market_data._shared import record_symbol as record_symbol

# Ordered, not sorted: the models, then the markers, then the exception.
__all__: list[str] = [  # noqa: RUF022
    "StockInstrument",
    "StockInstrumentTradability",
    "StockQuote",
    "Pricebook",
    "PricebookLevel",
    "PricebookPrice",
    "UnknownSymbol",
    "NoPrice",
    "UnknownSymbolError",
]
