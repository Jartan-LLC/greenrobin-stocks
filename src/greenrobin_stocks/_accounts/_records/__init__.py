"""Account records: profiles, positions, dividends, trades, tax lots and the unified account.

This sub-package holds the methods on ``SyncMethods`` and ``AsyncMethods`` that read the
user's profiles, the positions, the dividends, the day trades and margin calls, the account
summary, the tax lots and one account's unified record, and their models. Each topic module
holds its own ``SyncMethods`` and ``AsyncMethods`` beside its routines; this module composes
them, and fails the import when two topics define one member. It reads symbols through the
stock lookups of ``greenrobin_stocks._market_data``. It imports the account selection from
``greenrobin_stocks._accounts._selection``, never from ``greenrobin_stocks._accounts``, which
imports this package.

It also binds, package-private, the routines and helpers ``_holdings`` builds holdings
with; ``_holdings`` imports them from here. Only the classes in ``__all__`` are exported
from the package.
"""

# Each name but the topic modules re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._accounts._records import (
    day_trades,
    dividends,
    margin_calls,
    positions,
    summary,
    tax_lots,
    unified_account,
    user_profiles,
)
from greenrobin_stocks._accounts._records.day_trades import (
    DayTrade as DayTrade,
    DayTradeHistory as DayTradeHistory,
)
from greenrobin_stocks._accounts._records.dividends import (
    Dividend as Dividend,
    DividendSummary as DividendSummary,
    read_dividends_of as read_dividends_of,
    summarize_dividends as summarize_dividends,
    total_dividends as total_dividends,
)
from greenrobin_stocks._accounts._records.figures import (
    EXACT as EXACT,
    build_from_figures as build_from_figures,
    written as written,
)
from greenrobin_stocks._accounts._records.margin_calls import MarginCall as MarginCall
from greenrobin_stocks._accounts._records.positions import (
    StockPosition as StockPosition,
    read_positions as read_positions,
)
from greenrobin_stocks._accounts._records.summary import AccountSummary as AccountSummary
from greenrobin_stocks._accounts._records.tax_lots import (
    ClosedTaxLot as ClosedTaxLot,
    SelectedTaxLot as SelectedTaxLot,
    TaxLot as TaxLot,
)
from greenrobin_stocks._accounts._records.unified_account import (
    UnifiedAccount as UnifiedAccount,
    UnifiedAccountCrypto as UnifiedAccountCrypto,
    UnifiedAccountEquities as UnifiedAccountEquities,
    UnifiedAccountMarginHealth as UnifiedAccountMarginHealth,
    UnifiedAccountMoney as UnifiedAccountMoney,
)
from greenrobin_stocks._accounts._records.user_profiles import (
    BasicProfile as BasicProfile,
    InvestmentProfile as InvestmentProfile,
    SecurityProfile as SecurityProfile,
    UserProfile as UserProfile,
    UserProfileOrigin as UserProfileOrigin,
)
from greenrobin_stocks._core import AsyncCore, SyncCore, check_members

# Ordered, not sorted: the profiles, the positions, the dividends, the trading records, the
# summary, the tax lots, then the unified account.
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
    "UnifiedAccount",
    "UnifiedAccountEquities",
    "UnifiedAccountCrypto",
    "UnifiedAccountMarginHealth",
    "UnifiedAccountMoney",
]

CLIENT_DOC = ""


# The topics in the clients' method order: the profiles, the positions, the dividends, the
# summary, the trading records, then the unified account.
class SyncMethods(
    user_profiles.SyncMethods,
    positions.SyncMethods,
    dividends.SyncMethods,
    summary.SyncMethods,
    day_trades.SyncMethods,
    margin_calls.SyncMethods,
    tax_lots.SyncMethods,
    unified_account.SyncMethods,
):
    """The account-record methods on ``Client``."""


class AsyncMethods(
    user_profiles.AsyncMethods,
    positions.AsyncMethods,
    dividends.AsyncMethods,
    summary.AsyncMethods,
    day_trades.AsyncMethods,
    margin_calls.AsyncMethods,
    tax_lots.AsyncMethods,
    unified_account.AsyncMethods,
):
    """The account-record methods on ``AsyncClient``, as coroutines."""


check_members(SyncMethods, SyncCore, SyncMethods.__bases__)
check_members(AsyncMethods, AsyncCore, AsyncMethods.__bases__)
