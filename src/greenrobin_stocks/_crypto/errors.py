"""The exception a crypto pair lookup raises when no pair matches."""

from greenrobin_stocks._core import GreenrobinStocksError


class UnknownCryptoPairError(GreenrobinStocksError):
    """No crypto currency pair has the asset symbol or the pair id asked for.

    Raised by the crypto methods that look a pair up, by symbol (such as
    ``get_crypto_info``, ``get_crypto_id``, ``get_crypto_quote`` and
    ``get_crypto_historicals``, and the official Crypto Trading API's ``order_crypto_api_``
    methods) or by id (``get_crypto_info_by_id``), when Robinhood's currency pairs hold no
    match. It derives from ``GreenrobinStocksError``, so one ``except GreenrobinStocksError``
    also catches it.

    Attributes:
        symbol: The symbol asked for, as given, before trimming and upper-casing; ``None``
            for a lookup by id.
        crypto_id: The pair id asked for; ``None`` for a lookup by symbol.
    """

    def __init__(self, *, symbol: str | None = None, crypto_id: str | None = None) -> None:
        """Build the exception for one symbol or one pair id, naming it in the message.

        Args:
            symbol: The symbol no pair has, as the caller gave it.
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
            message = f"no crypto pair has asset code {symbol!r}"
        else:
            message = f"no crypto pair has id {crypto_id!r}"
        super().__init__(message)
