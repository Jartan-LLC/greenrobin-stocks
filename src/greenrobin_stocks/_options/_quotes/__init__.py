"""Option market data and finders (CAP-009 Scope 2, parent Scope 2).

Created empty by Scope 1; Scope 2 owns it. It imports the shared option vocabulary and
operations from ``greenrobin_stocks._options._lookups``, never from
``greenrobin_stocks._options``, which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The option market-data methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The option market-data methods on ``AsyncClient``, as coroutines."""
