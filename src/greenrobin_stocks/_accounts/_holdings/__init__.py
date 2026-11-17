"""Holdings (CAP-007 Scope 3): positions joined with their instruments, quotes and fundamentals.

Created empty by Scope 1; Scope 3 owns it. It imports the account selection
(I-007-001) from ``greenrobin_stocks._accounts._selection``, never from
``greenrobin_stocks._accounts``, which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The holdings methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The holdings methods on ``AsyncClient``, as coroutines."""
