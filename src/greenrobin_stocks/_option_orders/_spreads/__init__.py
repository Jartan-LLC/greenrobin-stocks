"""Option spread placement (CAP-011 Scope 3).

Created empty by Scope 1; Scope 3 owns it. It imports from
``greenrobin_stocks._option_orders._placement`` and
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The option spread methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The option spread methods on ``AsyncClient``, as coroutines."""
