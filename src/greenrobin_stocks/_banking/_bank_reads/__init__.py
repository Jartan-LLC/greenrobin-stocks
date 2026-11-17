"""Bank reads (CAP-008 Scope 2): linked bank accounts and the transfer history.

Created empty by Scope 1; Scope 2 owns it. The slot's composition, in
``greenrobin_stocks._banking``, isn't this sub-package's to edit. It imports the shared
records from ``greenrobin_stocks._banking._bank_records``, never from the slot, which
imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The bank-read methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The bank-read methods on ``AsyncClient``, as coroutines."""
