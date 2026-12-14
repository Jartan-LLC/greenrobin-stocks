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

Nothing in this package logs, retries or remembers an answer, or catches a request's exception
(the cancel-all run that counts a failed cancel is ``_orders.cancel_all``'s). Only the request
path resends a request, and a POST only after a 401, once the session is renewed, with the same
body. The module docstrings point here rather than repeat it.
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

# Package-private names the export reads, re-imported with a redundant alias (the form type
# checkers and ruff's F401 read as an explicit re-export) and kept out of __all__.
from greenrobin_stocks._crypto.orders import ORDERS_URL as ORDERS_URL
from greenrobin_stocks._crypto.reads import CURRENCY_PAIRS_URL as CURRENCY_PAIRS_URL
from greenrobin_stocks._crypto.reads import read_account_entries as read_account_entries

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
