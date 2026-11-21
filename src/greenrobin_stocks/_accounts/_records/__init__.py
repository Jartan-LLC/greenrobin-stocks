"""Account records: profiles, positions, dividends, trades and tax lots.

This sub-package holds ``load_user_profile``, ``load_basic_profile``,
``load_investment_profile``, ``load_security_profile``, ``get_all_positions``,
``get_open_stock_positions``, ``get_dividends``, ``get_total_dividends``,
``get_dividends_by_instrument``, ``get_day_trades``, ``get_margin_calls``,
``build_user_profile``, ``get_tax_lots``, ``get_selected_tax_lots`` and
``get_closed_tax_lots`` on ``SyncMethods`` and ``AsyncMethods``, and their models. It reads
symbols through the stock lookups of ``greenrobin_stocks._market_data``. It imports the
account selection from ``greenrobin_stocks._accounts._selection``, never from
``greenrobin_stocks._accounts``, which imports this package.

It also binds what ``_holdings`` builds holdings with, package-private: the routines
``read_open_positions``, ``read_dividends``, ``dividends_of_account``,
``summarize_dividends`` and ``total_dividends``, the exact ``decimal`` context ``EXACT`` and
``written``. ``_holdings`` imports them from here. Only
the classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._records.day_trades import DayTrade as DayTrade
from greenrobin_stocks._accounts._records.day_trades import DayTradeHistory as DayTradeHistory
from greenrobin_stocks._accounts._records.dividends import Dividend as Dividend
from greenrobin_stocks._accounts._records.dividends import DividendSummary as DividendSummary
from greenrobin_stocks._accounts._records.dividends import (
    dividends_of_account as dividends_of_account,
)
from greenrobin_stocks._accounts._records.dividends import read_dividends as read_dividends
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
from greenrobin_stocks._accounts._records.positions import (
    read_open_positions as read_open_positions,
)
from greenrobin_stocks._accounts._records.summary import AccountSummary as AccountSummary
from greenrobin_stocks._accounts._records.tax_lots import ClosedTaxLot as ClosedTaxLot
from greenrobin_stocks._accounts._records.tax_lots import SelectedTaxLot as SelectedTaxLot
from greenrobin_stocks._accounts._records.tax_lots import TaxLot as TaxLot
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
