"""The futures slot's orders: the futures cancel and the exception it raises."""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from greenrobin_stocks._futures._orders import errors, futures_methods
from greenrobin_stocks._futures._orders.errors import (
    NoContractAccountError as NoContractAccountError,
)

__all__: list[str] = []
__all__ += errors.__all__

CLIENT_DOC = ""


class SyncMethods(futures_methods.SyncMethods):
    """The futures order methods on ``Client``."""


class AsyncMethods(futures_methods.AsyncMethods):
    """The futures order methods on ``AsyncClient``, as coroutines."""


check_members(SyncMethods, SyncCore, [futures_methods.SyncMethods])
check_members(AsyncMethods, AsyncCore, [futures_methods.AsyncMethods])
check_exports([(errors.__name__, vars(errors), errors.__all__)])
