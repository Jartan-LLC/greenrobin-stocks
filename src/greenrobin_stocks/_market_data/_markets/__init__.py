"""Markets: markets, their hours and the movers.

It imports the shared lookup names as the slot root's docstring says.

The modules: ``methods`` holds the two mixins, each method a thin pair over one routine of
``reads``; ``arguments`` the argument rules checked before any request; ``urls`` the
endpoints; ``models`` the response models; ``errors`` ``UnknownMarketError``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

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
