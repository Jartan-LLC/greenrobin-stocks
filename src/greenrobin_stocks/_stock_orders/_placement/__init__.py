"""Stock order placement.

A placement runs in stages, which the module docstrings name by number: 1, the caller's
arguments checked into an ``OrderSpec`` (``checks``); 2 to 4, the account, instrument and quote
reads, with the tick check after the instrument read; 5, the request body (``bodies``); 6, the one
POST. ``pipeline`` runs stages 2 to 6.

It imports the stock-order vocabulary from ``greenrobin_stocks._stock_orders._history``, never
from ``greenrobin_stocks._stock_orders``, which imports this package. Besides the mixins, it
binds only the names the tax-lot sell imports from it. ``bodies.new_ref_id`` is the one point a
test replaces to fix an order's ``ref_id``.

The order methods are in ``methods``; nothing here is exported from the package.
"""

from greenrobin_stocks._stock_orders._placement.checks import (
    Asked as Asked,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    LimitSpec as LimitSpec,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    MarketSpec as MarketSpec,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    Numbers as Numbers,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_order as check_order,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_positive as check_positive,
)
from greenrobin_stocks._stock_orders._placement.methods import (
    AsyncMethods as AsyncMethods,
)
from greenrobin_stocks._stock_orders._placement.methods import (
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._stock_orders._placement.pipeline import (
    prepare_order as prepare_order,
)
from greenrobin_stocks._stock_orders._placement.pipeline import (
    send_order as send_order,
)

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
