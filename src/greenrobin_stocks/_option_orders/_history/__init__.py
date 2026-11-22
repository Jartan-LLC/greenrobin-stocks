"""Option order history, open orders and cancels, and the option-order vocabulary.

This sub-package holds the history and cancel methods of ``SyncMethods`` and
``AsyncMethods``, the ``OptionOrder`` model and its nested models, and the vocabulary every
option-order sub-package shares: ``OPTION_ORDERS_URL``, ``check_order_id``,
``build_option_order``, ``order_of_reply``, ``list_option_orders`` and
``read_option_order``. ``check_order_id`` is the accounts slot's order-id check, re-imported,
so the stock and option orders refuse an order id by one rule.

``_placement`` and ``_spreads`` import the vocabulary from here; another slot that needs
it imports it from ``greenrobin_stocks._option_orders``, which re-imports it. Only the
classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts import check_order_id as check_order_id
from greenrobin_stocks._option_orders._history.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._option_orders._history.methods import SyncMethods as SyncMethods
from greenrobin_stocks._option_orders._history.models import OptionOrder as OptionOrder
from greenrobin_stocks._option_orders._history.models import (
    OptionOrderExecution as OptionOrderExecution,
)
from greenrobin_stocks._option_orders._history.models import OptionOrderLeg as OptionOrderLeg
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL as OPTION_ORDERS_URL,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    build_option_order as build_option_order,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    list_option_orders as list_option_orders,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    order_of_reply as order_of_reply,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    read_option_order as read_option_order,
)

# The model first, then its nested models, the order the reference page lists them in.
__all__: list[str] = ["OptionOrder", "OptionOrderLeg", "OptionOrderExecution"]  # noqa: RUF022

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
