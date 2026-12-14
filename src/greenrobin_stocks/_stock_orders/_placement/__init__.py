"""Stock order placement.

A placement runs in stages, which the module docstrings name by number: 1, the caller's
arguments checked into an ``OrderSpec`` (``checks``); 2 to 4, the account, instrument and quote
reads, with the tick check after the instrument read; 5, the request body (``bodies``); 6, the one
POST. ``pipeline`` runs stages 2 to 6.

It imports the stock-order vocabulary from ``greenrobin_stocks._stock_orders._history``, never
from ``greenrobin_stocks._stock_orders``, which imports this package. Besides the mixins, it
binds only the names the tax-lot sell imports from it.

The order methods are in one module per order kind (``market_methods``, ``priced_methods``,
``trailing_methods``, ``generic_methods``), each holding a ``Client`` mixin and its
``AsyncClient`` twin. The mixins here derive from theirs, and at import a method two of them
define fails naming it. Nothing here is exported from the package.
"""

# The _core module, not its names: besides the mixins, this package binds only what the tax-lot
# sell imports from it.
from greenrobin_stocks import _core
from greenrobin_stocks._stock_orders._placement import (
    generic_methods,
    market_methods,
    priced_methods,
    trailing_methods,
)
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
from greenrobin_stocks._stock_orders._placement.pipeline import (
    prepare_order as prepare_order,
)
from greenrobin_stocks._stock_orders._placement.pipeline import (
    send_order as send_order,
)

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(
    market_methods.SyncMethods,
    priced_methods.SyncMethods,
    trailing_methods.SyncMethods,
    generic_methods.SyncMethods,
):
    """The stock order placement methods on ``Client``."""


class AsyncMethods(
    market_methods.AsyncMethods,
    priced_methods.AsyncMethods,
    trailing_methods.AsyncMethods,
    generic_methods.AsyncMethods,
):
    """The stock order placement methods on ``AsyncClient``, as coroutines."""


_core.check_members(SyncMethods, _core.SyncCore, SyncMethods.__bases__)
_core.check_members(AsyncMethods, _core.AsyncCore, AsyncMethods.__bases__)
