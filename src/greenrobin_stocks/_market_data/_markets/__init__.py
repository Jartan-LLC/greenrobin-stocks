"""Markets: markets, their hours and the movers.

This sub-package holds the markets methods of ``SyncMethods`` and ``AsyncMethods``, their
models and ``UnknownMarketError``. Only the classes in ``__all__`` are exported from the
package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._market_data._markets.errors import UnknownMarketError as UnknownMarketError
from greenrobin_stocks._market_data._markets.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._market_data._markets.methods import SyncMethods as SyncMethods
from greenrobin_stocks._market_data._markets.models import (
    EquityOptionsExtendedHours as EquityOptionsExtendedHours,
)
from greenrobin_stocks._market_data._markets.models import (
    IndexOptionsExtendedHours as IndexOptionsExtendedHours,
)
from greenrobin_stocks._market_data._markets.models import Market as Market
from greenrobin_stocks._market_data._markets.models import MarketHours as MarketHours
from greenrobin_stocks._market_data._markets.models import Mover as Mover
from greenrobin_stocks._market_data._markets.models import (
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
