"""Stock sells of chosen tax lots.

``lots`` checks the caller's arguments and adds the lot fields, ``routine`` runs placement's stages
with them, and ``methods`` holds ``order_sell_tax_lot``. The package exports ``TaxLotToSell``.
"""

from greenrobin_stocks._stock_orders._tax_lots.lots import TaxLotToSell as TaxLotToSell
from greenrobin_stocks._stock_orders._tax_lots.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)

__all__: list[str] = ["TaxLotToSell"]

CLIENT_DOC = ""
