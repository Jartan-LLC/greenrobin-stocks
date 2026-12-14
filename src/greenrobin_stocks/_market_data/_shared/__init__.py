"""The names the market-data sub-packages share and none of them owns.

The lookup vocabulary (markers, the unknown-symbol exception, the symbol input rules),
``InstrumentRef``, and the batched read with its matching value. This layer sits below
``_lookups``, ``_company`` and ``_markets`` and imports none of them, nor the slot root, so
each can import it without reaching into a sibling's package. It exports nothing from the
package: ``_lookups`` re-exports these names, and its ``__all__`` lists the exported ones.
"""

from greenrobin_stocks._market_data._shared.assembly import (
    Matching as Matching,
    SymbolsEndpoint as SymbolsEndpoint,
    assemble as assemble,
    read_by_symbols as read_by_symbols,
    record_symbol as record_symbol,
)
from greenrobin_stocks._market_data._shared.instrument_ref import InstrumentRef as InstrumentRef
from greenrobin_stocks._market_data._shared.vocabulary import (
    NoPrice as NoPrice,
    NotFound as NotFound,
    PriceField as PriceField,
    PriceType as PriceType,
    Symbols as Symbols,
    UnknownSymbol as UnknownSymbol,
    UnknownSymbolError as UnknownSymbolError,
    normalize_symbol as normalize_symbol,
    normalize_symbols as normalize_symbols,
)
