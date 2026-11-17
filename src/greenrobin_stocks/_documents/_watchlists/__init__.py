"""Watchlists (CAP-013 Scopes 2 and 3): watchlist reads, then watchlist edits.

Created empty by Scope 1, the document list and downloads; Scope 2 of CAP-013's
architecture (``epm-1-ep-12-arm``) owns it, then Scope 3. The slot's composition,
``greenrobin_stocks._documents``, is not theirs to edit: it already composes this
package's mixins and ``__all__``.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The watchlist methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The watchlist methods on ``AsyncClient``, as coroutines."""
