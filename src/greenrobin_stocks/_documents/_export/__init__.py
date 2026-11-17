"""The CSV export (CAP-013 Scope 4): stock, option and crypto order history written as CSV.

Created empty by Scope 1, the document list and downloads; Scope 4 of CAP-013's
architecture (``epm-1-ep-12-arm``) owns it. The slot's composition,
``greenrobin_stocks._documents``, is not its to edit: it already composes this package's
mixins and ``__all__``.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The CSV export methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The CSV export methods on ``AsyncClient``, as coroutines."""
