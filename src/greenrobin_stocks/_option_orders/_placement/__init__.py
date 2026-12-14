"""Single-leg option order placement.

It imports the option-order vocabulary from
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

Every name below is package-private: defined in its module, re-imported here, and exported
from no package. It binds only the names ``_spreads``, the slot's composition and the
placement tests import from this package. The single-leg order methods on both clients are
the mixins of ``methods``.
"""

# Each name is re-imported with a redundant alias, the form type checkers and ruff's
# F401 read as an explicit re-export.
from greenrobin_stocks._option_orders._placement.bodies import OrderLeg as OrderLeg
from greenrobin_stocks._option_orders._placement.bodies import build_order_body as build_order_body
from greenrobin_stocks._option_orders._placement.checks import DIRECTIONS as DIRECTIONS
from greenrobin_stocks._option_orders._placement.checks import OPTION_TYPES as OPTION_TYPES
from greenrobin_stocks._option_orders._placement.checks import POSITION_EFFECTS as POSITION_EFFECTS
from greenrobin_stocks._option_orders._placement.checks import SIDES as SIDES
from greenrobin_stocks._option_orders._placement.checks import TIMES_IN_FORCE as TIMES_IN_FORCE
from greenrobin_stocks._option_orders._placement.checks import ContractTarget as ContractTarget
from greenrobin_stocks._option_orders._placement.checks import IdTarget as IdTarget
from greenrobin_stocks._option_orders._placement.checks import OrderKind as OrderKind
from greenrobin_stocks._option_orders._placement.checks import RawContract as RawContract
from greenrobin_stocks._option_orders._placement.checks import RawOptionId as RawOptionId
from greenrobin_stocks._option_orders._placement.checks import RawPrice as RawPrice
from greenrobin_stocks._option_orders._placement.checks import Side as Side
from greenrobin_stocks._option_orders._placement.checks import SingleLegArgs as SingleLegArgs
from greenrobin_stocks._option_orders._placement.checks import SingleLegSpec as SingleLegSpec
from greenrobin_stocks._option_orders._placement.checks import TimeInForce as TimeInForce
from greenrobin_stocks._option_orders._placement.checks import check_choice as check_choice
from greenrobin_stocks._option_orders._placement.checks import (
    check_contract_target as check_contract_target,
)
from greenrobin_stocks._option_orders._placement.checks import check_option_id as check_option_id
from greenrobin_stocks._option_orders._placement.checks import check_price as check_price
from greenrobin_stocks._option_orders._placement.checks import (
    check_whole_quantity as check_whole_quantity,
)
from greenrobin_stocks._option_orders._placement.checks import single_leg_order as single_leg_order
from greenrobin_stocks._option_orders._placement.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._option_orders._placement.methods import SyncMethods as SyncMethods
from greenrobin_stocks._option_orders._placement.pipeline import find_option as find_option
from greenrobin_stocks._option_orders._placement.pipeline import place_order as place_order
from greenrobin_stocks._option_orders._placement.pipeline import (
    place_single_leg as place_single_leg,
)
from greenrobin_stocks._option_orders._placement.pipeline import (
    send_option_order as send_option_order,
)

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
