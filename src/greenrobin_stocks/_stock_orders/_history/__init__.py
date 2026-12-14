"""Stock order history, and the stock-order vocabulary the slot shares.

This sub-package holds the history methods of ``SyncMethods`` and ``AsyncMethods``, the
``StockOrder`` model and its nested models, and the vocabulary every stock-order sub-package
shares, re-imported below.

``_cancels``, ``_placement`` and ``_tax_lots`` import the vocabulary from here;
``greenrobin_stocks._stock_orders`` re-imports ``ORDERS_URL`` and ``list_order_items``: a slot
that needs one imports it from there.
Only the classes in ``__all__`` are exported from the package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._stock_orders._history.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._stock_orders._history.methods import SyncMethods as SyncMethods
from greenrobin_stocks._stock_orders._history.models import StockOrder as StockOrder
from greenrobin_stocks._stock_orders._history.models import (
    StockOrderExecution as StockOrderExecution,
)
from greenrobin_stocks._stock_orders._history.models import (
    StockOrderNotional as StockOrderNotional,
)
from greenrobin_stocks._stock_orders._history.vocabulary import ORDERS_URL as ORDERS_URL
from greenrobin_stocks._stock_orders._history.vocabulary import (
    build_stock_order as build_stock_order,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    by_account_asked as by_account_asked,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    list_order_items as list_order_items,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    list_stock_orders as list_stock_orders,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    order_account_of_read as order_account_of_read,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    order_of_reply as order_of_reply,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    read_stock_order as read_stock_order,
)

__all__: list[str] = ["StockOrder", "StockOrderExecution", "StockOrderNotional"]

CLIENT_DOC = ""
