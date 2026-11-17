"""Portfolio history (CAP-007 Scope 4): an account's historical portfolio values.

This sub-package holds ``get_historical_portfolio`` on ``SyncMethods`` and
``AsyncMethods``, and the ``PortfolioHistoricalSeries`` and ``PortfolioHistoricalBar``
models it returns, which it exports. It imports the account selection (I-007-001) from
``greenrobin_stocks._accounts._selection``, never from ``greenrobin_stocks._accounts``,
which imports this package. No other package imports from it.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._history.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._history.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalBar as PortfolioHistoricalBar,
)
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalSeries as PortfolioHistoricalSeries,
)

# Ordered, not sorted: the series, then its bar.
__all__: list[str] = ["PortfolioHistoricalSeries", "PortfolioHistoricalBar"]  # noqa: RUF022

CLIENT_DOC = ""
