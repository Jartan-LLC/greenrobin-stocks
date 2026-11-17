"""The sessions package: login, logout and session renewal.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only.
It fills the five names every slot has, which the composition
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

Other slots that keep a private file of their own write it with ``write_private``, importable
from here, so every such file follows one rule: ``0600`` after every write, a directory the
library creates ``0700``, an existing directory's mode kept.
"""

import os
from typing import TypedDict, Unpack

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore
from greenrobin_stocks._sessions.settings import resolve_settings
from greenrobin_stocks._sessions.state import LoginKind, LoginState, SessionState
from greenrobin_stocks._sessions.store import write_private as write_private

__all__ = ["LoginKind", "LoginState"]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = """\
The session file is ``<session_path>/robinhood<session_name>.session.json``. Its settings are
checked when the client is built: a setting of the wrong type raises ``TypeError``, and an
``expires_in`` below 1 raises ``ValueError``, each naming the setting.

``session_path`` is a ``str`` or an ``os.PathLike`` giving a ``str``. ``None`` or ``""``, the
default, means ``~/.tokens``, read from the home directory when the client is built; where
there is no home directory, pass ``session_path``, even with ``store_session=False``. A
relative ``session_path`` is resolved against the working directory once, when the client is
built, so a later change of directory moves nothing; ``~`` is not expanded. ``session_name``,
a ``str``, is added to the file's name, ``""`` by default.

``store_session``, a ``bool``, says whether a login stores its session: with ``True``, the
default, a login uses and writes the session file; with ``False``, a login deletes an
existing session file and writes none.

``expires_in``, an ``int`` of at least 1 second, and ``scope``, a ``str``, are sent with the
login as the token lifetime and scope asked for; they default to ``86400`` and
``"internal"``. ``keep_alive_age`` is described with the keep-alive."""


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

    Raises:
        TypeError: A setting has a type it doesn't accept; the message names it.
        ValueError: ``expires_in`` is below 1; the message names it.
    """
    state.register(
        SessionState(settings=resolve_settings(settings), keep_alive_age=settings["keep_alive_age"])
    )
