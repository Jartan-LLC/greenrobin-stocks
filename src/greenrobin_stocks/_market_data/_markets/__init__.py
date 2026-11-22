"""Markets: markets, their hours and the movers.

It imports the shared lookup names as the slot root's docstring says.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The market methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The market methods on ``AsyncClient``, as coroutines."""
