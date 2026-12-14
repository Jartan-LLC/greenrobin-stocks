"""The names the market-data sub-packages share and none of them owns.

The lookup vocabulary (markers, the unknown-symbol exception, the symbol input rules),
``InstrumentRef``, and the batched read with its matching value. This layer sits below
``_lookups``, ``_company`` and ``_markets`` and imports none of them, nor the slot root, so
each can import it without reaching into a sibling's package. It exports nothing from the
package: ``_lookups`` re-exports these names, and its ``__all__`` lists the exported ones.
"""

from greenrobin_stocks._market_data._shared.assembly import Matching as Matching
from greenrobin_stocks._market_data._shared.assembly import SymbolsEndpoint as SymbolsEndpoint
from greenrobin_stocks._market_data._shared.assembly import assemble as assemble
from greenrobin_stocks._market_data._shared.assembly import read_by_symbols as read_by_symbols
from greenrobin_stocks._market_data._shared.assembly import record_symbol as record_symbol
from greenrobin_stocks._market_data._shared.instrument_ref import InstrumentRef as InstrumentRef
from greenrobin_stocks._market_data._shared.vocabulary import NoPrice as NoPrice
from greenrobin_stocks._market_data._shared.vocabulary import NotFound as NotFound
from greenrobin_stocks._market_data._shared.vocabulary import PriceField as PriceField
from greenrobin_stocks._market_data._shared.vocabulary import PriceType as PriceType
from greenrobin_stocks._market_data._shared.vocabulary import Symbols as Symbols
from greenrobin_stocks._market_data._shared.vocabulary import UnknownSymbol as UnknownSymbol
from greenrobin_stocks._market_data._shared.vocabulary import (
    UnknownSymbolError as UnknownSymbolError,
)
from greenrobin_stocks._market_data._shared.vocabulary import (
    normalize_symbol as normalize_symbol,
)
from greenrobin_stocks._market_data._shared.vocabulary import (
    normalize_symbols as normalize_symbols,
)
