"""Single-leg option order placement (CAP-011 Scope 2).

Created empty by Scope 1; Scope 2 owns it. It imports the option-order vocabulary from
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The single-leg option placement methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The single-leg option placement methods on ``AsyncClient``, as coroutines."""
