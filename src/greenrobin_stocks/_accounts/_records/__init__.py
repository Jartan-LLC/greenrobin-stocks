"""Account records: profiles, positions, dividends, trades and tax lots.

This sub-package holds the methods on ``SyncMethods`` and ``AsyncMethods`` that read the
user's profiles, the positions, the dividends, the day trades and margin calls, the account
summary and the tax lots, and their models. It reads symbols through the stock lookups of
``greenrobin_stocks._market_data``. It imports the account selection from
``greenrobin_stocks._accounts._selection``, never from ``greenrobin_stocks._accounts``,
which imports this package.

It also binds, package-private, the routines and helpers ``_holdings`` builds holdings
with; ``_holdings`` imports them from here. It also binds ``check_order_id``, the order
areas' shared order-id check (``_orders.ids``), which the tax-lot reads use and the slot
re-imports for other slots. Only the classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._records.day_trades import DayTrade as DayTrade
from greenrobin_stocks._accounts._records.day_trades import DayTradeHistory as DayTradeHistory
from greenrobin_stocks._accounts._records.dividends import Dividend as Dividend
from greenrobin_stocks._accounts._records.dividends import DividendSummary as DividendSummary
from greenrobin_stocks._accounts._records.dividends import (
    read_dividends_of as read_dividends_of,
)
from greenrobin_stocks._accounts._records.dividends import (
    summarize_dividends as summarize_dividends,
)
from greenrobin_stocks._accounts._records.dividends import total_dividends as total_dividends
from greenrobin_stocks._accounts._records.figures import EXACT as EXACT
from greenrobin_stocks._accounts._records.figures import written as written
from greenrobin_stocks._accounts._records.margin_calls import MarginCall as MarginCall
from greenrobin_stocks._accounts._records.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._records.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._records.positions import StockPosition as StockPosition
from greenrobin_stocks._accounts._records.positions import read_positions as read_positions
from greenrobin_stocks._accounts._records.summary import AccountSummary as AccountSummary
from greenrobin_stocks._accounts._records.tax_lots import ClosedTaxLot as ClosedTaxLot
from greenrobin_stocks._accounts._records.tax_lots import SelectedTaxLot as SelectedTaxLot
from greenrobin_stocks._accounts._records.tax_lots import TaxLot as TaxLot
from greenrobin_stocks._accounts._records.tax_lots import check_order_id as check_order_id
from greenrobin_stocks._accounts._records.user_profiles import BasicProfile as BasicProfile
from greenrobin_stocks._accounts._records.user_profiles import (
    InvestmentProfile as InvestmentProfile,
)
from greenrobin_stocks._accounts._records.user_profiles import (
    SecurityProfile as SecurityProfile,
)
from greenrobin_stocks._accounts._records.user_profiles import UserProfile as UserProfile
from greenrobin_stocks._accounts._records.user_profiles import (
    UserProfileOrigin as UserProfileOrigin,
)

# Ordered, not sorted: the profiles, the positions, the dividends, the trading records, the
# summary, then the tax lots.
__all__: list[str] = [  # noqa: RUF022
    "UserProfile",
    "UserProfileOrigin",
    "BasicProfile",
    "InvestmentProfile",
    "SecurityProfile",
    "StockPosition",
    "Dividend",
    "DividendSummary",
    "DayTradeHistory",
    "DayTrade",
    "MarginCall",
    "AccountSummary",
    "TaxLot",
    "SelectedTaxLot",
    "ClosedTaxLot",
]

CLIENT_DOC = ""
