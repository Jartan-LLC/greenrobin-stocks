"""The streaming package: streaming quote updates.

This slot adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It
fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states.

Its method is ``stream_quotes``, a subscription to quote updates. Its modules:
``methods`` (the two mixins), ``opening`` (the checks, lookup, token read, upgrade and
handshake), ``owner`` (the owner that holds each stream's connection and closes it),
``protocol`` (dxLink's messages), ``streams`` (the two stream classes), ``models`` (the
update model) and ``errors``. Each stream holds its own state, and the client's state
records each open stream connection for the client's close; the construction hook sets up
nothing.
"""

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._streaming.errors import (
    QuoteStreamEndedError,
    QuoteStreamError,
    QuoteStreamTimeoutError,
    UnknownQuoteSymbolsError,
)
from greenrobin_stocks._streaming.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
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

CLIENT_DOC = ""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
