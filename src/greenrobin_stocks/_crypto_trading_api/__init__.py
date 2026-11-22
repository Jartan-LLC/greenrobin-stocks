"""The Crypto Trading API package: Robinhood's official Crypto Trading API.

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

The slot reaches Robinhood's official Crypto Trading API (#86), which signs each request
with the caller's API key and Ed25519 private key instead of the app session. Its modules:
``methods`` (the key mixins: ``set_crypto_api_keys``, ``save_crypto_api_keys`` and
``load_crypto_api_keys``), ``keys`` (the checked keys and the per-client holder the
construction hook registers), ``keyfile`` (the private key file beside the session file),
``signed``, ``errors``, ``checks`` (the argument checks the reads and orders share),
``read_models`` (the read models), ``reads`` (the read mixins: the account, trading pairs,
holdings, best bid and ask and estimated prices), ``order_models`` (the order and its
configuration and fills), ``order_errors`` (the unusable-pair error, and the exceptions
raised once an order's POST has gone out) and ``order_calls`` (the order mixins: placing,
listing, reading and cancelling orders). ``SyncMethods`` and ``AsyncMethods`` here derive
from the ``methods``, ``reads`` and ``order_calls`` mixins in that order; at import, a member
two define fails naming it.

``signed`` holds, in no ``__all__``, ``OFFICIAL_HOST`` and the routines the reads and orders
send through, ``signed_exchange``, ``signed_request`` and ``signed_pages``, each refusing
before any effect when the client holds no keys, and raising ``CryptoApiKeysRefusedError``
on a 401. ``reads`` holds the read the orders build on, also in no ``__all__``:
``trading_pairs_for_normalized_symbols``.
"""

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore, check_members
from greenrobin_stocks._crypto_trading_api import methods, order_calls, reads
from greenrobin_stocks._crypto_trading_api.errors import (
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.order_errors import (
    CryptoApiOrderConnectionFailedError,
    CryptoApiOrderKeysRefusedError,
    CryptoApiOrderRefusedError,
    CryptoApiOrderRetryLaterError,
    CryptoApiOrderSentError,
    CryptoApiOrderTimeoutError,
    CryptoApiOrderUnexpectedResponseError,
    CryptoApiOrderUnreadableFieldError,
    CryptoApiPairUnusableError,
)
from greenrobin_stocks._crypto_trading_api.order_models import (
    CryptoApiOrder,
    CryptoApiOrderConfig,
    CryptoApiOrderExecution,
)
from greenrobin_stocks._crypto_trading_api.read_models import (
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    CryptoApiHolding,
    CryptoApiTradingPair,
)

__all__: list[str] = ["CryptoApiKeysMissingError", "CryptoApiKeysRefusedError"]
__all__ += [
    "CryptoApiAccount",
    "CryptoApiBidAsk",
    "CryptoApiEstimatedPrice",
    "CryptoApiHolding",
    "CryptoApiTradingPair",
]
__all__ += [
    "CryptoApiOrder",
    "CryptoApiOrderConfig",
    "CryptoApiOrderConnectionFailedError",
    "CryptoApiOrderExecution",
    "CryptoApiOrderKeysRefusedError",
    "CryptoApiOrderRefusedError",
    "CryptoApiOrderRetryLaterError",
    "CryptoApiOrderSentError",
    "CryptoApiOrderTimeoutError",
    "CryptoApiOrderUnexpectedResponseError",
    "CryptoApiOrderUnreadableFieldError",
    "CryptoApiPairUnusableError",
]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(methods.SyncMethods, reads.SyncMethods, order_calls.SyncMethods):
    """The official Crypto Trading API methods on ``Client``."""


class AsyncMethods(methods.AsyncMethods, reads.AsyncMethods, order_calls.AsyncMethods):
    """The official Crypto Trading API methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state; it gets a holder with no keys.
    """
    state.register(CryptoTradingApiState())


check_members(
    SyncMethods, SyncCore, [methods.SyncMethods, reads.SyncMethods, order_calls.SyncMethods]
)
check_members(
    AsyncMethods, AsyncCore, [methods.AsyncMethods, reads.AsyncMethods, order_calls.AsyncMethods]
)
