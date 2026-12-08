"""Option market data and finders.

Where it imports the shared option vocabulary and operations from is set in the
``greenrobin_stocks._options`` docstring.

This sub-package holds the market-data and finder methods of ``SyncMethods`` and
``AsyncMethods``, the ``OptionQuote`` model and the ``QuotedOption`` finder result,
``ProfitabilityKeywords``, the profitability finder's keyword class, and
``quotes_for_options``, the one routine that reads option market data, in batches of
``MARKET_DATA_BATCH`` options. The market-data names (``UnknownSymbol``, the symbol and
id rules) come from ``greenrobin_stocks._market_data``. The routine and its batch limit are
importable from here, and are in no ``__all__``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._options._quotes.batch import MARKET_DATA_BATCH as MARKET_DATA_BATCH
from greenrobin_stocks._options._quotes.batch import quotes_for_options as quotes_for_options
from greenrobin_stocks._options._quotes.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._options._quotes.methods import SyncMethods as SyncMethods
from greenrobin_stocks._options._quotes.models import OptionQuote as OptionQuote
from greenrobin_stocks._options._quotes.models import QuotedOption as QuotedOption
from greenrobin_stocks._options._quotes.profitability import (
    ProfitabilityKeywords as ProfitabilityKeywords,
)

# Ordered, not sorted: the models, then the keyword class.
__all__: list[str] = ["OptionQuote", "QuotedOption", "ProfitabilityKeywords"]  # noqa: RUF022
