"""Markets: market data that isn't about one stock, such as market hours. No methods yet."""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The market methods on ``Client``; none yet."""


class AsyncMethods(AsyncCore):
    """The market methods on ``AsyncClient``, as coroutines; none yet."""
