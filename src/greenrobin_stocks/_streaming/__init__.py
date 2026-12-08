"""The streaming package: streaming quote updates.

This slot adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

Its method is ``stream_quotes``, a subscription to quote updates. Its modules:
``methods`` (the two mixins), ``opening`` (the checks, lookup, token read, upgrade and
handshake), ``protocol`` (dxLink's messages), ``streams`` (the two stream classes),
``models`` (the update model) and ``errors``. Each stream holds its own state; the
construction hook sets up nothing.
"""

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._streaming.errors import (
    QuoteStreamEndedError,
    QuoteStreamError,
    QuoteStreamTimeoutError,
    UnknownQuoteSymbolsError,
)
from greenrobin_stocks._streaming.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._streaming.methods import SyncMethods as SyncMethods
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from greenrobin_stocks._streaming.streams import AsyncQuoteStream, QuoteStream

__all__: list[str] = [
    "AsyncQuoteStream",
    "QuoteStream",
    "QuoteStreamEndedError",
    "QuoteStreamError",
    "QuoteStreamTimeoutError",
    "StockQuoteUpdate",
    "UnknownQuoteSymbolsError",
]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
