"""Portfolio history (CAP-007 Scope 4): an account's historical portfolio values.

Created empty by Scope 1; Scope 4 owns it. It imports the account selection
(I-007-001) from ``greenrobin_stocks._accounts._selection``, never from
``greenrobin_stocks._accounts``, which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The portfolio-history methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The portfolio-history methods on ``AsyncClient``, as coroutines."""
