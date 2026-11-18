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
``methods`` (the two mixins: ``set_crypto_api_keys``, ``save_crypto_api_keys`` and
``load_crypto_api_keys``), ``keys`` (the checked keys and the per-client holder the
construction hook registers), ``keyfile`` (the private key file beside the session file),
``signed`` and ``errors``.

``signed`` holds LI-002, the routines later scopes' reads and orders send through, in no
``__all__``: ``OFFICIAL_HOST``, ``signed_request`` and ``signed_pages``, each refusing
before any effect when the client holds no keys, and raising ``CryptoApiKeysRefusedError``
on a 401.
"""

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._crypto_trading_api.errors import (
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._crypto_trading_api.methods import SyncMethods as SyncMethods

__all__: list[str] = ["CryptoApiKeysMissingError", "CryptoApiKeysRefusedError"]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state; it gets a holder with no keys.
    """
    state.register(CryptoTradingApiState())
