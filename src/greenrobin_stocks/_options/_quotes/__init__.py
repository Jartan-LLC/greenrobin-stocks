"""Option market data and finders: their methods and models, and ``quotes_for_options``.

``quotes_for_options``, the one routine that reads option market data, and its batch limit
``MARKET_DATA_BATCH`` are importable from here and in no ``__all__``.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._options._quotes.batch import (
    MARKET_DATA_BATCH as MARKET_DATA_BATCH,
    quotes_for_options as quotes_for_options,
)
from greenrobin_stocks._options._quotes.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._options._quotes.models import (
    NoTradableChain as NoTradableChain,
    OptionQuote as OptionQuote,
    QuotedOption as QuotedOption,
)
from greenrobin_stocks._options._quotes.profitability import (
    ProfitabilityKeywords as ProfitabilityKeywords,
)

# Ordered, not sorted: the models, then the keyword class.
__all__: list[str] = ["OptionQuote", "QuotedOption", "NoTradableChain", "ProfitabilityKeywords"]  # noqa: RUF022
