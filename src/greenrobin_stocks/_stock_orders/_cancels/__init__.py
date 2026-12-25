"""Stock open orders, cancels and cancel-all, which return history's ``StockOrder``."""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._stock_orders._cancels.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)

__all__: list[str] = []

CLIENT_DOC = ""
