"""Company data: fundamentals, ratings, earnings, news, splits and historicals.

``fundamentals_for_refs``, the historicals ``Interval`` alias, its ``INTERVALS`` and the
historicals check with its ``HistoricalsRule`` serve other areas, which import them from the slot
root; none of them is in an ``__all__``.
"""

from greenrobin_stocks._market_data._company.arguments import (
    INTERVALS as INTERVALS,
    HistoricalsRule as HistoricalsRule,
    Interval as Interval,
    check_historicals_arguments as check_historicals_arguments,
)
from greenrobin_stocks._market_data._company.fundamentals import (
    fundamentals_for_refs as fundamentals_for_refs,
    fundamentals_for_symbols as fundamentals_for_symbols,
)
from greenrobin_stocks._market_data._company.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._market_data._company.models import (
    Earnings as Earnings,
    EarningsCall as EarningsCall,
    EarningsEps as EarningsEps,
    EarningsReport as EarningsReport,
    Fundamentals as Fundamentals,
    NewsArticle as NewsArticle,
    Rating as Rating,
    RatingOverview as RatingOverview,
    RatingSummary as RatingSummary,
    Split as Split,
    StockHistoricalBar as StockHistoricalBar,
    StockHistoricalSeries as StockHistoricalSeries,
)

# Ordered, not sorted: each record before the records nested in it.
__all__: list[str] = [  # noqa: RUF022
    "Fundamentals",
    "StockHistoricalSeries",
    "StockHistoricalBar",
    "RatingOverview",
    "RatingSummary",
    "Rating",
    "Earnings",
    "EarningsEps",
    "EarningsReport",
    "EarningsCall",
    "NewsArticle",
    "Split",
]
