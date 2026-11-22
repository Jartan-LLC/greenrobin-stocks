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

from greenrobin_stocks._stock_orders._placement.bodies import (
    TAX_LOT_ORDER_FORM_VERSION as TAX_LOT_ORDER_FORM_VERSION,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    SESSIONS as SESSIONS,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    TIMES_IN_FORCE as TIMES_IN_FORCE,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    OrderKind as OrderKind,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    OrderSpec as OrderSpec,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    Session as Session,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    TimeInForce as TimeInForce,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_choice as check_choice,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_market_time_in_force as check_market_time_in_force,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_positive as check_positive,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_prices as check_prices,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_quantity as check_quantity,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_session as check_session,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_symbol as check_symbol,
)
from greenrobin_stocks._stock_orders._placement.increments import (
    exact_context as exact_context,
)
from greenrobin_stocks._stock_orders._placement.increments import (
    finite_exponent as finite_exponent,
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
