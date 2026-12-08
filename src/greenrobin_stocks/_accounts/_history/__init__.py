"""Portfolio history: an account's historical portfolio values.

This sub-package holds ``get_historical_portfolio`` on ``SyncMethods`` and
``AsyncMethods``, and the ``PortfolioHistoricalSeries``, ``PortfolioHistoricalPoint``,
``PortfolioHistoricalAmount``, ``PortfolioHistoricalSpanSet`` and ``PortfolioHistoricalSpan``
models it returns, which it exports. It imports the account selection from
``greenrobin_stocks._accounts._selection``, never from ``greenrobin_stocks._accounts``,
which imports this package. No other package imports from it.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._history.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._history.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalAmount as PortfolioHistoricalAmount,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalPoint as PortfolioHistoricalPoint,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalSeries as PortfolioHistoricalSeries,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalSpan as PortfolioHistoricalSpan,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalSpanSet as PortfolioHistoricalSpanSet,
)

# Ordered, not sorted: the series, its point, the point's amount, then the span list and its
# entry.
__all__: list[str] = [  # noqa: RUF022
    "PortfolioHistoricalSeries",
    "PortfolioHistoricalPoint",
    "PortfolioHistoricalAmount",
    "PortfolioHistoricalSpanSet",
    "PortfolioHistoricalSpan",
]

CLIENT_DOC = ""
