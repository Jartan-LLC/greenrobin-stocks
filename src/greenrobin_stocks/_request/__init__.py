"""The request path's package: its settings, construction hook and doc fragments.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package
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
"""

from dataclasses import dataclass

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore

# The routines an area's methods send through, imported from here; not exported.
from greenrobin_stocks._request.entries import request as request
from greenrobin_stocks._request.entries import request_document as request_document
from greenrobin_stocks._request.errors import (
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.pagination import paginate as paginate
from greenrobin_stocks._request.values import JSONValue as JSONValue

__all__: list[str] = [
    "ConnectionFailedError",
    "RequestFailedError",
    "RequestRefusedError",
    "RequestTimeoutError",
    "UnexpectedResponseError",
]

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
