"""The futures slot's orders (CAP-018 Scope 3): futures and event-contract orders and cancels.

Created empty by the reads, with the five names the slot composes; the orders scope fills
it from its own modules, over the reads' routines (LI-002), and changes neither the slot's
composition nor ``_reads``. A product's modules (``<product>_placement``,
``<product>_methods``) exist only where the reachability finding lets it build an order or
a cancel: today the futures cancel. ``errors`` holds the product-neutral exception and
``checks`` the checks both products would share. The mixins derive from the products'
methods, futures then event contracts, and ``__all__`` lists ``errors``' exports. At
import, a member two products define, or one defines beside the core base, and a class two
modules export, fail naming it.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from greenrobin_stocks._futures._orders import errors, futures_methods
from greenrobin_stocks._futures._orders.errors import (
    NoContractAccountError as NoContractAccountError,
)

__all__: list[str] = []
__all__ += errors.__all__

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(futures_methods.SyncMethods):
    """The futures order methods on ``Client``."""


class AsyncMethods(futures_methods.AsyncMethods):
    """The futures order methods on ``AsyncClient``, as coroutines."""


check_members(SyncMethods, SyncCore, [futures_methods.SyncMethods])
check_members(AsyncMethods, AsyncCore, [futures_methods.AsyncMethods])
check_exports([(errors.__name__, vars(errors), errors.__all__)])
