"""The exceptions the official Crypto Trading API slot raises."""

from greenrobin_stocks._core import GreenrobinStocksError


class CryptoApiKeysMissingError(GreenrobinStocksError):
    """The client holds no Crypto Trading API keys, so nothing can be saved or signed.

    Raised by ``save_crypto_api_keys`` before any file is written, and by a request to the
    official Crypto Trading API before anything is sent. Give the client its keys with
    ``set_crypto_api_keys``, or load them with ``load_crypto_api_keys``, first.
    """

    def __init__(self) -> None:
        """Build the exception; its message says which methods give a client keys."""
        super().__init__(
            "This client holds no Crypto Trading API keys: call set_crypto_api_keys or "
            "load_crypto_api_keys first"
        )
