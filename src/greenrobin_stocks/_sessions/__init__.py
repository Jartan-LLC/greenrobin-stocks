"""The sessions slot (CAP-005): login, logout and session renewal.

CAP-005 adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. Created empty, it fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state and its session settings by
  keyword (``construct(state, **settings)``), to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.
"""

import os
from typing import TypedDict, Unpack

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore

__all__: list[str] = []

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SessionConstructArgs(TypedDict):
    """The constructors' session settings, which both pass to ``construct`` on every client.

    Each key is the constructor parameter of the same name, passed as the caller gave it or
    as its default. The hook's body reads them as ``settings[...]``.
    """

    session_path: str | os.PathLike[str] | None
    session_name: str
    store_session: bool
    expires_in: int
    scope: str
    keep_alive_age: float | None


class SyncMethods(SyncCore):
    """The session methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The session methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState, **settings: Unpack[SessionConstructArgs]) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
        **settings: The constructor's session settings, as ``SessionConstructArgs`` lists
            them.
    """
