"""Markets: the markets Robinhood lists, their hours and the S&P 500 movers."""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._market_data._markets.errors import UnknownMarketError as UnknownMarketError
from greenrobin_stocks._market_data._markets.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._market_data._markets.models import (
    EquityOptionsExtendedHours as EquityOptionsExtendedHours,
    IndexOptionsExtendedHours as IndexOptionsExtendedHours,
    Market as Market,
    MarketHours as MarketHours,
    Mover as Mover,
    MoverPriceMovement as MoverPriceMovement,
)

# Ordered, not sorted: each model before the models it nests, then the exception.
__all__: list[str] = [  # noqa: RUF022
    "Market",
    "MarketHours",
    "IndexOptionsExtendedHours",
    "EquityOptionsExtendedHours",
    "Mover",
    "MoverPriceMovement",
    "UnknownMarketError",
]
