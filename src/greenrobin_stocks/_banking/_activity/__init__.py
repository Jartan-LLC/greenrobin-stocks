"""Activity (CAP-008 Scope 3): notifications, card transactions and the other activity reads.

Created empty by Scope 1; Scope 3 owns it. The slot's composition, in
``greenrobin_stocks._banking``, isn't this sub-package's to edit, and this package never
imports the slot, which imports it.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The activity methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The activity methods on ``AsyncClient``, as coroutines."""
