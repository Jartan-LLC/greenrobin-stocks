"""The exception a crypto pair lookup raises when no pair matches."""

from typing import Literal

from greenrobin_stocks._core import GreenrobinStocksError


class UnknownCryptoPairError(GreenrobinStocksError):
    """No crypto currency pair has the asset code, pair symbol or pair id asked for.

    Raised by a crypto method that looks a pair up, by symbol or by id, the Crypto Trading
    API's ``order_crypto_api_`` methods included, when Robinhood's currency pairs hold no
    match.

    Attributes:
        symbol: The symbol asked for: app crypto's lookups give the asset code or the pair
            (such as ``"DOGE-USD"``) they matched, the symbol trimmed and upper-cased; the
            Crypto Trading API's ``order_crypto_api_`` methods give the symbol as the caller
            gave it. ``None`` for a lookup by id.
        crypto_id: The pair id asked for; ``None`` for a lookup by symbol.
    """

    def __init__(
        self,
        *,
        symbol: str | None = None,
        crypto_id: str | None = None,
        noun: Literal["asset code", "symbol"] = "asset code",
    ) -> None:
        """Build the exception for one symbol or one pair id, naming it in the message.

        Args:
            symbol: The symbol no pair has: the asset code or pair app crypto's lookups
                matched, trimmed and upper-cased, or the Crypto Trading API's symbol as the
                caller gave it.
            crypto_id: The pair id no pair has.
            noun: What the message calls ``symbol``: ``"asset code"`` for an asset code app
                crypto looked up, ``"symbol"`` for a pair symbol, app crypto's
                ``"<ASSET>-<QUOTE>"`` form or the Crypto Trading API's.

        Raises:
            TypeError: Neither or both of ``symbol`` and ``crypto_id`` are given.
        """
        if (symbol is None) == (crypto_id is None):
            msg = "give exactly one of symbol and crypto_id"
            raise TypeError(msg)
        self.symbol = symbol
        self.crypto_id = crypto_id
        if symbol is not None:
            message = f"no crypto pair has {noun} {symbol!r}"
        else:
            message = f"no crypto pair has id {crypto_id!r}"
        super().__init__(message)
