"""Stock sells of chosen tax lots.

It imports from ``greenrobin_stocks._stock_orders._placement`` and
``greenrobin_stocks._stock_orders._history``, never from ``greenrobin_stocks._stock_orders``,
which imports this package.

``order_sell_tax_lot`` is in ``methods``: ``lots`` checks the caller's arguments and adds the
lot fields, and ``routine`` runs placement's stages with them. Nothing here is exported from the
package.
"""

from greenrobin_stocks._stock_orders._tax_lots.methods import (
    AsyncMethods as AsyncMethods,
)
from greenrobin_stocks._stock_orders._tax_lots.methods import (
    SyncMethods as SyncMethods,
)

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
