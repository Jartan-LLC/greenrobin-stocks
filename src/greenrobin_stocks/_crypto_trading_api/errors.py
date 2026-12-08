"""The exceptions the official Crypto Trading API slot raises."""

from typing import ClassVar

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._request import RequestRefusedError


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


class CryptoApiKeysRefusedError(RequestRefusedError):
    """Robinhood refused the API key or the signature of an official Crypto Trading API request.

    Robinhood answered 401. A signed request has no session to renew, so the 401 is taken as
    Robinhood refusing the API key or the signature, which carries a timestamp: check the
    keys and the machine's clock. The request is not sent again. ``status`` and ``body`` hold
    Robinhood's answer, as for any ``RequestRefusedError``, so a caller catching that
    catches this too. Neither the message nor an attribute holds a key or the signature.
    Raised by a cancel in ``cancel_all_crypto_api_orders``, it stops the run: the orders
    cancelled before it stay cancelled, the cancels left aren't sent, and a note on it counts
    the orders cancelled, failed and not attempted.
    """

    _phrase: ClassVar[str] = "Robinhood refused the API key or the signature"

    def __init__(
        self,
        *,
        method: str,
        url: str,
        status: int | None = None,
        body: object | None = None,
        detail: str | None = None,
    ) -> None:
        """Build the exception; its message ends by saying to check the keys and the clock.

        Args:
            method: The request's method, in any case.
            url: The URL the call requested, redacted here if it isn't already.
            status: The HTTP status of the answer.
            body: The answer's body.
            detail: A short fixed reason, in place of the keys-and-clock one.
        """
        super().__init__(
            method=method,
            url=url,
            status=status,
            body=body,
            detail=(
                "check the keys and the machine's clock: the signature carries a timestamp"
                if detail is None
                else detail
            ),
        )
