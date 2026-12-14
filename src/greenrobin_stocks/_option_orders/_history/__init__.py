"""Option order history, open orders and cancels, and the option-order vocabulary.

The vocabulary is what every option-order sub-package shares to address, read and build
orders. Only the classes in ``__all__`` are exported from the package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._option_orders._history.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._option_orders._history.models import (
    OptionOrder as OptionOrder,
    OptionOrderExecution as OptionOrderExecution,
    OptionOrderLeg as OptionOrderLeg,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL as OPTION_ORDERS_URL,
    build_option_order as build_option_order,
    list_option_order_items as list_option_order_items,
    list_option_orders as list_option_orders,
    order_of_reply as order_of_reply,
    read_option_order as read_option_order,
)

# Ordered, not sorted, so the model reads before the models it nests.
__all__: list[str] = ["OptionOrder", "OptionOrderLeg", "OptionOrderExecution"]  # noqa: RUF022

CLIENT_DOC = ""
