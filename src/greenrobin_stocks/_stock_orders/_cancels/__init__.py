"""Stock open orders, cancels and cancel-all.

This sub-package holds the open-order and cancel methods of ``SyncMethods`` and
``AsyncMethods``, over the open-order window. It imports the stock-order vocabulary from
``greenrobin_stocks._stock_orders._history``, never from ``greenrobin_stocks._stock_orders``,
which imports this package. It exports nothing: its methods return history's ``StockOrder``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._stock_orders._cancels.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._stock_orders._cancels.methods import SyncMethods as SyncMethods

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
