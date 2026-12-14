"""Stock open orders, cancels and cancel-all.

This sub-package holds the open-order and cancel methods of ``SyncMethods`` and
``AsyncMethods``, over the open-order window. It imports the stock-order vocabulary from
``greenrobin_stocks._stock_orders._history``, never from ``greenrobin_stocks._stock_orders``,
which imports this package. It exports nothing: its methods return history's ``StockOrder``.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._stock_orders._cancels.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._stock_orders._cancels.methods import SyncMethods as SyncMethods

__all__: list[str] = []

CLIENT_DOC = ""
