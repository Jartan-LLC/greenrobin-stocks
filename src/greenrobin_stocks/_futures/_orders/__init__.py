"""The futures slot's orders: the futures cancel and the exception it raises.

It holds the names the slot composes, filled from its own modules over the reads' routines,
and changes neither the slot's composition nor ``_reads``. ``futures_placement`` holds the
cancel's routine, ``futures_methods`` the clients' methods over it, and ``errors`` the
exception, which ``__all__`` lists. At import, a member defined beside the core base, or a
class two modules export, fails naming it.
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
