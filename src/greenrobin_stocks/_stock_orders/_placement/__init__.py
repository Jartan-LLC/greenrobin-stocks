"""Stock order placement.

A placement runs in six stages, which the module docstrings name by number: 1, the caller's
arguments checked into an ``OrderSpec`` (``checks``); 2 to 4, the account, instrument and quote
reads, with the tick check after the instrument read; 5, the request body (``bodies``); 6, the one
POST. ``pipeline`` runs stages 2 to 6.

It imports the stock-order vocabulary from ``greenrobin_stocks._stock_orders._history``, never
from ``greenrobin_stocks._stock_orders``, which imports this package. The tax-lot sell imports
from here the ``check_*`` helpers, ``OrderKind``, ``OrderSpec``, ``Session``, ``TimeInForce``,
``SESSIONS`` and ``TIMES_IN_FORCE`` of ``checks``, ``prepare_order`` and ``send_order`` of
``pipeline``, and ``TAX_LOT_ORDER_FORM_VERSION``, the order form version its body replaces
placement's with. The other stage names bound here (``Side``, ``TrailType``, the three order
builders of ``checks`` and ``place_order``) have no importer in the library outside this
package; the placement tests check them as part of the stage contract. ``bodies.new_ref_id``
is the one point a test replaces to fix an order's ``ref_id``.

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
    Side as Side,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    TimeInForce as TimeInForce,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    TrailType as TrailType,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_choice as check_choice,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    check_market_sell_time_in_force as check_market_sell_time_in_force,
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
from greenrobin_stocks._stock_orders._placement.checks import (
    dollar_order as dollar_order,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    quantity_order as quantity_order,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    trailing_order as trailing_order,
)
from greenrobin_stocks._stock_orders._placement.methods import (
    AsyncMethods as AsyncMethods,
)
from greenrobin_stocks._stock_orders._placement.methods import (
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._stock_orders._placement.pipeline import (
    place_order as place_order,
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
