"""Account records (CAP-007 Scope 2): the other profiles, positions, dividends and day trades.

Created empty by Scope 1; Scope 2 owns it. It imports the account selection
(I-007-001) from ``greenrobin_stocks._accounts._selection``, never from
``greenrobin_stocks._accounts``, which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The account-record methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The account-record methods on ``AsyncClient``, as coroutines."""
