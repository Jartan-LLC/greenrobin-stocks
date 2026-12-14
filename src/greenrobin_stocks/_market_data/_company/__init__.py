"""Company data: fundamentals, ratings, earnings, news, splits and historicals.

It imports the shared lookup names as the slot root's docstring says.

``methods`` holds the two mixins, each method a thin pair over one routine of
``fundamentals``, ``historicals`` or ``reads``; ``models`` holds the models, ``arguments``
the historicals options and their check, and ``urls`` the endpoints.
``fundamentals_for_symbols`` is the routine behind ``get_fundamentals``;
``fundamentals_for_refs`` serves other areas, as do the historicals ``Interval`` alias, its
``INTERVALS`` and the historicals check with its ``HistoricalsRule``. None of them is in an
``__all__``.
"""

from greenrobin_stocks._market_data._company.arguments import INTERVALS as INTERVALS
from greenrobin_stocks._market_data._company.arguments import HistoricalsRule as HistoricalsRule
from greenrobin_stocks._market_data._company.arguments import Interval as Interval
from greenrobin_stocks._market_data._company.arguments import (
    check_historicals_arguments as check_historicals_arguments,
)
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
