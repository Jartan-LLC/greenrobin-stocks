"""The futures slot's orders (CAP-018 Scope 3): futures and event-contract orders and cancels.

Created empty by the reads, with the five names the slot composes; the orders scope fills
it from its own modules, over the reads' routines (LI-002), and changes neither the slot's
composition nor ``_reads``.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The futures order methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The futures order methods on ``AsyncClient``, as coroutines."""
