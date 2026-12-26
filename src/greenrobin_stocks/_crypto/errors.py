"""The exception a crypto pair lookup raises when no pair matches."""

from typing import Literal

from greenrobin_stocks._core import GreenrobinStocksError


class UnknownCryptoPairError(GreenrobinStocksError):
    """No crypto currency pair has the asset code, pair symbol or pair id asked for.

    Raised by the crypto methods that look a pair up, the Crypto Trading API's
    ``order_crypto_api_`` methods included.

    Attributes:
        symbol: The symbol asked for: trimmed and upper-cased from app crypto's methods, as the
            caller gave it from the Crypto Trading API's ``order_crypto_api_`` methods; ``None``
            for a lookup by id.
        crypto_id: The pair id asked for; ``None`` for a lookup by symbol.
    """

    def __init__(
        self,
        *,
        symbol: str | None = None,
        crypto_id: str | None = None,
        # The library's own raise sites pass "symbol" for a pair symbol (app crypto's
        # "<ASSET>-<QUOTE>" form or the Crypto Trading API's); private so callers see
        # only symbol and crypto_id.
        _noun: Literal["asset code", "symbol"] = "asset code",
    ) -> None:
        """Build the exception for one symbol or one pair id, naming it in the message.

        Args:
            symbol: The symbol no pair has.
            crypto_id: The pair id no pair has.

        Raises:
            TypeError: Neither or both of ``symbol`` and ``crypto_id`` are given.
        """
        if (symbol is None) == (crypto_id is None):
            msg = "give exactly one of symbol and crypto_id"
            raise TypeError(msg)
        self.symbol = symbol
        self.crypto_id = crypto_id
        if symbol is not None:
            message = f"no crypto pair has {_noun} {symbol!r}"
        else:
            message = f"no crypto pair has id {crypto_id!r}"
        super().__init__(message)
