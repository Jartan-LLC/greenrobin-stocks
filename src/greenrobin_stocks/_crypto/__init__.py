"""The crypto package: crypto data and crypto orders.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It
fills the five names every slot has, which the composition (``_clients.py``) and the package
root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.
"""

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._crypto.errors import UnknownCryptoPairError
from greenrobin_stocks._crypto.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._crypto.methods import SyncMethods as SyncMethods
from greenrobin_stocks._crypto.models import (
    CryptoAccount,
    CryptoCurrency,
    CryptoHistoricalBar,
    CryptoOrder,
    CryptoOrderExecution,
    CryptoPosition,
    CryptoQuote,
    CurrencyPair,
)
from greenrobin_stocks._crypto.order_errors import NoCryptoAccountError, UnusableCryptoDataError

__all__: list[str] = [
    "CryptoAccount",
    "CryptoCurrency",
    "CryptoHistoricalBar",
    "CryptoOrder",
    "CryptoOrderExecution",
    "CryptoPosition",
    "CryptoQuote",
    "CurrencyPair",
    "NoCryptoAccountError",
    "UnknownCryptoPairError",
    "UnusableCryptoDataError",
]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
