"""Option positions and price history (CAP-009 Scope 3, parent Scope 3).

Created empty by Scope 1; Scope 3 owns it. It imports the shared option vocabulary and
operations from ``greenrobin_stocks._options._lookups``, never from
``greenrobin_stocks._options``, which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The option position and price-history methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The option position and price-history methods on ``AsyncClient``, as coroutines."""
