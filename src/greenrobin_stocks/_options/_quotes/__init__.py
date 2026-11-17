"""Option market data and finders (CAP-009 Scope 2, parent Scope 2).

Created empty by Scope 1; Scope 2 owns it. It imports the shared option vocabulary and
operations from ``greenrobin_stocks._options._lookups``, never from
``greenrobin_stocks._options``, which imports this package.

This sub-package holds the market-data and finder methods of ``SyncMethods`` and
``AsyncMethods``, the ``OptionQuote`` model and the ``QuotedOption`` finder result, and
``quotes_for_options``, the one routine that reads option market data, in batches of
``MARKET_DATA_BATCH`` options. CAP-006's names (``UnknownSymbol``, the symbol and id
rules) come from ``greenrobin_stocks._market_data``. The routine and its batch limit are
importable from here for later writers of the slot, and are in no ``__all__``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._options._quotes.batch import MARKET_DATA_BATCH as MARKET_DATA_BATCH
from greenrobin_stocks._options._quotes.batch import quotes_for_options as quotes_for_options
from greenrobin_stocks._options._quotes.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._options._quotes.methods import SyncMethods as SyncMethods
from greenrobin_stocks._options._quotes.models import OptionQuote as OptionQuote
from greenrobin_stocks._options._quotes.models import QuotedOption as QuotedOption

__all__: list[str] = ["OptionQuote", "QuotedOption"]
