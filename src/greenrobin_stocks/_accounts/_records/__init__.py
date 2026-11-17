"""Account records (CAP-007 Scope 2): the profiles, positions, dividends and the summary.

This sub-package holds ``load_user_profile``, ``load_basic_profile``,
``load_investment_profile``, ``load_security_profile``, ``get_all_positions``,
``get_open_stock_positions``, ``get_dividends``, ``get_total_dividends``,
``get_dividends_by_instrument`` and ``build_user_profile`` on ``SyncMethods`` and
``AsyncMethods``, and their models. It imports the account selection (I-007-001) from
``greenrobin_stocks._accounts._selection``, never from ``greenrobin_stocks._accounts``,
which imports this package.

It also binds the routines ``_holdings`` reads holdings with, package-private:
``read_open_positions``, ``read_dividends``, ``dividends_of_account``,
``summarize_dividends`` and ``total_dividends``. ``_holdings`` imports them from here. Only
the classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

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
from greenrobin_stocks._accounts._records.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._records.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._records.positions import StockPosition as StockPosition
from greenrobin_stocks._accounts._records.positions import (
    read_open_positions as read_open_positions,
)
from greenrobin_stocks._accounts._records.summary import AccountSummary as AccountSummary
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

# Ordered, not sorted: the profiles, the positions, the dividends, then the summary.
__all__: list[str] = [  # noqa: RUF022
    "UserProfile",
    "UserProfileOrigin",
    "BasicProfile",
    "InvestmentProfile",
    "SecurityProfile",
    "StockPosition",
    "Dividend",
    "DividendSummary",
    "AccountSummary",
]

CLIENT_DOC = ""
