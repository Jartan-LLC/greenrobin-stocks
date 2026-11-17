"""Company data (CAP-006 Scope 2): fundamentals, ratings, events, earnings, news, splits and historicals.

Created empty by Scope 1; Scope 2 owns it. It imports the shared lookup vocabulary from
``greenrobin_stocks._market_data._lookups``, never from ``greenrobin_stocks._market_data``,
which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The company-data methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The company-data methods on ``AsyncClient``, as coroutines."""
