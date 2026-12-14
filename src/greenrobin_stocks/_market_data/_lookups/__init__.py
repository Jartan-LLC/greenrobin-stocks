"""Instrument and quote lookups, and the vocabulary the slot shares.

This sub-package holds the lookup methods of ``SyncMethods`` and ``AsyncMethods``, their
models, the URL and id checks, and the operations other areas call. It re-exports, from the
shared layer ``_shared``, the classes of it that the slot exports: the markers
``UnknownSymbol`` and ``NoPrice`` and the exception ``UnknownSymbolError``. Only the classes
in ``__all__`` are exported from the package; the slot root's docstring says which code
imports the other names, and from where.
"""

from greenrobin_stocks._market_data._lookups.checks import (
    check_instrument_id as check_instrument_id,
    check_instrument_url as check_instrument_url,
    instrument_id_of_url as instrument_id_of_url,
)
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_for_symbol as instrument_for_symbol,
    instrument_id_for_symbol as instrument_id_for_symbol,
    instruments_for_ids as instruments_for_ids,
    symbol_by_url as symbol_by_url,
)
from greenrobin_stocks._market_data._lookups.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._market_data._lookups.models import (
    Pricebook as Pricebook,
    PricebookLevel as PricebookLevel,
    PricebookPrice as PricebookPrice,
    StockInstrument as StockInstrument,
    StockInstrumentTradability as StockInstrumentTradability,
    StockQuote as StockQuote,
)
from greenrobin_stocks._market_data._lookups.quotes import (
    instrument_refs_for_symbols as instrument_refs_for_symbols,
    price_or_no_price as price_or_no_price,
    quote_for_symbol as quote_for_symbol,
    quotes_for_symbols as quotes_for_symbols,
    select_price as select_price,
)
from greenrobin_stocks._market_data._shared import (
    NoPrice as NoPrice,
    UnknownSymbol as UnknownSymbol,
    UnknownSymbolError as UnknownSymbolError,
)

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
