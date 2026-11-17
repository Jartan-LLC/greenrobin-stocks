"""Single-leg option order placement (CAP-011 Scope 2).

Created empty by Scope 1; Scope 2 owns it. It imports the option-order vocabulary from
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

The stages of an option order are package-private names defined in its modules and
re-imported here: the choices and stage-1 checks (``checks``), the tick rule (``ticks``),
the request body (``bodies``) and the lookup, send and placement routines (``pipeline``).
``_spreads`` imports them from here; none is exported from the package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

# Each stage name is re-imported with a redundant alias, the form type checkers and ruff's
# F401 read as an explicit re-export.
from greenrobin_stocks._option_orders._placement.bodies import OrderLeg as OrderLeg
from greenrobin_stocks._option_orders._placement.bodies import build_order_body as build_order_body
from greenrobin_stocks._option_orders._placement.bodies import new_ref_id as new_ref_id
from greenrobin_stocks._option_orders._placement.checks import DIRECTIONS as DIRECTIONS
from greenrobin_stocks._option_orders._placement.checks import OPTION_TYPES as OPTION_TYPES
from greenrobin_stocks._option_orders._placement.checks import POSITION_EFFECTS as POSITION_EFFECTS
from greenrobin_stocks._option_orders._placement.checks import SIDES as SIDES
from greenrobin_stocks._option_orders._placement.checks import TIMES_IN_FORCE as TIMES_IN_FORCE
from greenrobin_stocks._option_orders._placement.checks import ContractTarget as ContractTarget
from greenrobin_stocks._option_orders._placement.checks import IdTarget as IdTarget
from greenrobin_stocks._option_orders._placement.checks import OrderKind as OrderKind
from greenrobin_stocks._option_orders._placement.checks import RawContract as RawContract
from greenrobin_stocks._option_orders._placement.checks import Side as Side
from greenrobin_stocks._option_orders._placement.checks import SingleLegArgs as SingleLegArgs
from greenrobin_stocks._option_orders._placement.checks import SingleLegSpec as SingleLegSpec
from greenrobin_stocks._option_orders._placement.checks import check_choice as check_choice
from greenrobin_stocks._option_orders._placement.checks import (
    check_direction_for_side as check_direction_for_side,
)
from greenrobin_stocks._option_orders._placement.checks import check_price as check_price
from greenrobin_stocks._option_orders._placement.checks import (
    check_whole_quantity as check_whole_quantity,
)
from greenrobin_stocks._option_orders._placement.checks import single_leg_order as single_leg_order
from greenrobin_stocks._option_orders._placement.pipeline import find_option as find_option
from greenrobin_stocks._option_orders._placement.pipeline import (
    place_single_leg as place_single_leg,
)
from greenrobin_stocks._option_orders._placement.pipeline import (
    send_option_order as send_option_order,
)
from greenrobin_stocks._option_orders._placement.ticks import check_tick as check_tick

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The single-leg option placement methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The single-leg option placement methods on ``AsyncClient``, as coroutines."""
