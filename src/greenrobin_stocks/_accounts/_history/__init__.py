"""Portfolio history: an account's historical portfolio values.

It imports the account selection from ``_selection``, never from ``greenrobin_stocks._accounts``,
which imports this package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._accounts._history.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalPoint as PortfolioHistoricalPoint,
    PortfolioHistoricalSeries as PortfolioHistoricalSeries,
    PortfolioHistoricalSpan as PortfolioHistoricalSpan,
    PortfolioHistoricalSpanSet as PortfolioHistoricalSpanSet,
)

# Ordered, not sorted: the series, its point, then the span list and its entry.
__all__: list[str] = [  # noqa: RUF022
    "PortfolioHistoricalSeries",
    "PortfolioHistoricalPoint",
    "PortfolioHistoricalSpanSet",
    "PortfolioHistoricalSpan",
]

CLIENT_DOC = ""
