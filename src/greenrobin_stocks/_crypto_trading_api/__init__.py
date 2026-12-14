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

The slot reaches Robinhood's official Crypto Trading API (#86): it holds a client's API key
and Ed25519 private key, and signs each request with them instead of the app session, for
the account and market reads and the orders. ``SyncMethods`` and ``AsyncMethods`` here
derive from the ``key_methods``, ``reads``, ``order_placement``, ``order_reads``,
``order_cancels`` and ``raw_requests`` mixins in that order; at import, a member two define
fails naming it.
"""

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore, check_members
from greenrobin_stocks._crypto_trading_api import (
    key_methods,
    order_cancels,
    order_placement,
    order_reads,
    raw_requests,
    reads,
)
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
    "CryptoApiPairUnusableError",
]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(
    key_methods.SyncMethods,
    reads.SyncMethods,
    order_placement.SyncMethods,
    order_reads.SyncMethods,
    order_cancels.SyncMethods,
    raw_requests.SyncMethods,
):
    """The official Crypto Trading API methods on ``Client``."""


class AsyncMethods(
    key_methods.AsyncMethods,
    reads.AsyncMethods,
    order_placement.AsyncMethods,
    order_reads.AsyncMethods,
    order_cancels.AsyncMethods,
    raw_requests.AsyncMethods,
):
    """The official Crypto Trading API methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state; it gets a holder with no keys.
    """
    state.register(CryptoTradingApiState())


check_members(
    SyncMethods,
    SyncCore,
    [
        key_methods.SyncMethods,
        reads.SyncMethods,
        order_placement.SyncMethods,
        order_reads.SyncMethods,
        order_cancels.SyncMethods,
        raw_requests.SyncMethods,
    ],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [
        key_methods.AsyncMethods,
        reads.AsyncMethods,
        order_placement.AsyncMethods,
        order_reads.AsyncMethods,
        order_cancels.AsyncMethods,
        raw_requests.AsyncMethods,
    ],
)
