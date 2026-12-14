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

from greenrobin_stocks._stock_orders._history.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._stock_orders._history.models import (
    StockOrder as StockOrder,
    StockOrderExecution as StockOrderExecution,
    StockOrderNotional as StockOrderNotional,
)
from greenrobin_stocks._stock_orders._history.vocabulary import (
    ORDERS_URL as ORDERS_URL,
    build_stock_order as build_stock_order,
    by_account_asked as by_account_asked,
    list_order_items as list_order_items,
    list_stock_orders as list_stock_orders,
    order_account_of_read as order_account_of_read,
    order_of_reply as order_of_reply,
    order_url as order_url,
    read_stock_order as read_stock_order,
)

__all__: list[str] = ["StockOrder", "StockOrderExecution", "StockOrderNotional"]

CLIENT_DOC = ""
