"""The Crypto Trading API slot (CAP-020): the Crypto Trading API (a Could: the slot stays empty if it never runs).

CAP-020 adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. Created empty, it fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.
"""

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore

__all__: list[str] = []

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The Crypto Trading API methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The Crypto Trading API methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
