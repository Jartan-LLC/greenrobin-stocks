"""The crypto package: crypto data and crypto orders.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It fills
the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and ``CLIENT_DOC``
by the contract ``greenrobin_stocks._core.seam`` states.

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

# Package-private names the export reads, kept out of __all__.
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

CLIENT_DOC = ""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
