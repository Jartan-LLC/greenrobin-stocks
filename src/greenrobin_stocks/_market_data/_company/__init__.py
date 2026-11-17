"""Company data (CAP-006 Scope 2): fundamentals, ratings, events, earnings, news, splits and historicals.

Created empty by Scope 1; Scope 2 owns it. It imports the shared lookup vocabulary from
``greenrobin_stocks._market_data._lookups``, never from ``greenrobin_stocks._market_data``,
which imports this package.

``methods`` holds the two mixins, each method a thin pair over one routine of
``fundamentals``, ``historicals`` or ``reads``; ``models`` holds the models, ``arguments``
the historicals options and their check, and ``urls`` the endpoints. The fundamentals
routines ``fundamentals_for_refs`` and ``fundamentals_for_symbols`` serve other areas and
are in no ``__all__``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._market_data._company.fundamentals import (
    fundamentals_for_refs as fundamentals_for_refs,
)
from greenrobin_stocks._market_data._company.fundamentals import (
    fundamentals_for_symbols as fundamentals_for_symbols,
)
from greenrobin_stocks._market_data._company.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._market_data._company.methods import SyncMethods as SyncMethods
from greenrobin_stocks._market_data._company.models import Earnings as Earnings
from greenrobin_stocks._market_data._company.models import EarningsCall as EarningsCall
from greenrobin_stocks._market_data._company.models import EarningsEps as EarningsEps
from greenrobin_stocks._market_data._company.models import EarningsReport as EarningsReport
from greenrobin_stocks._market_data._company.models import Fundamentals as Fundamentals
from greenrobin_stocks._market_data._company.models import NewsArticle as NewsArticle
from greenrobin_stocks._market_data._company.models import OptionEvent as OptionEvent
from greenrobin_stocks._market_data._company.models import Rating as Rating
from greenrobin_stocks._market_data._company.models import RatingOverview as RatingOverview
from greenrobin_stocks._market_data._company.models import RatingSummary as RatingSummary
from greenrobin_stocks._market_data._company.models import Split as Split
from greenrobin_stocks._market_data._company.models import (
    StockHistoricalBar as StockHistoricalBar,
)
from greenrobin_stocks._market_data._company.models import (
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
    "OptionEvent",
    "Earnings",
    "EarningsEps",
    "EarningsReport",
    "EarningsCall",
    "NewsArticle",
    "Split",
]
