"""The request path's slot (CAP-003): its settings, construction hook and doc fragments.

CAP-003 adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition (``_clients.py``) and
the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state and its ``timeout``, first of
  all the slots' hooks.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

This slot alone also fills ``TIMEOUT_DOC``, since ``timeout`` is its setting.
``greenrobin_stocks._core.seam`` states the rules each name follows.

For now the hook only records ``timeout`` as given; the request path replaces its body and
the fragments with the default, validation and limits it applies.
"""

from dataclasses import dataclass

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore

__all__: list[str] = []

# Completes the ``timeout`` entry of both constructors' docstrings.
TIMEOUT_DOC = ""
# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The request path's methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The request path's methods on ``AsyncClient``, as coroutines."""


@dataclass
class RequestSettings:
    """One client's request settings.

    Attributes:
        timeout: The ``timeout`` the client was built with, or ``OMITTED`` if left out.
    """

    timeout: float


def construct(state: ClientState, timeout: float) -> None:
    """Register a new client's request settings; the constructor calls it once.

    Args:
        state: The new client's state.
        timeout: The constructor's ``timeout``, as given, ``OMITTED`` included.
    """
    state.register(RequestSettings(timeout))
