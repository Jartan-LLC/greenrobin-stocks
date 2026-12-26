"""Holdings: positions joined with their instruments, quotes and fundamentals.

It imports from ``_selection`` and ``_records``, never from ``greenrobin_stocks._accounts``,
which imports this package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._accounts._holdings.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._accounts._holdings.models import StockHolding as StockHolding

__all__: list[str] = ["StockHolding"]

CLIENT_DOC = ""
