"""The exceptions a crypto order raises before it is sent, for account state or pair data.

Neither is a ``ValueError``, which a refused argument raises, nor a request failure: both
derive from ``GreenrobinStocksError`` alone, so a caller can handle them apart, and one
``except GreenrobinStocksError`` catches them with every other library exception.
"""

from greenrobin_stocks._core import GreenrobinStocksError

NO_CRYPTO_ACCOUNT = "this login has no crypto account: open one in Robinhood before trading crypto"

# The reasons an UnusableCryptoDataError gives for its field.
NO_ID = "is absent"
ABSENT_OR_NOT_POSITIVE = "is absent, zero or negative"
ROUNDS_TO_ZERO = "rounds down to zero at the pair's price increment"
TOO_LONG_TO_WRITE = "is too long to write"


class NoCryptoAccountError(GreenrobinStocksError):
    """The login has no crypto account, so a crypto order can't be placed.

    Raised by every crypto order method after the crypto account read, when that read
    finds no crypto account; nothing else is sent: no pair, quote or order request. Open a
    crypto account in Robinhood before trading crypto.
    """

    def __init__(self) -> None:
        """Build the exception, with its fixed message."""
        super().__init__(NO_CRYPTO_ACCOUNT)


class UnusableCryptoDataError(GreenrobinStocksError):
    """Robinhood's account, pair or quote data can't place the crypto order asked for.

    Raised before the order is sent, and nothing is sent after it: the crypto account has
    no id, the pair has no id or an unusable price or quantity increment, or the quote price
    a market order uses is unusable. The message names the symbol, the field, the reason
    and, once known, the pair's id, and no other value Robinhood sent.

    Attributes:
        symbol: The symbol of the order, as the caller gave it.
        pair_id: The pair's id once the pair is read; ``None`` when ``field`` is
            ``"CryptoAccount.id"`` or ``"CurrencyPair.id"``.
        field: The model and field that can't be used, such as
            ``"CurrencyPair.min_order_price_increment"`` or ``"CryptoQuote.bid_price"``.
        reason: Why: ``"is absent"`` for an id, ``"is absent, zero or negative"``,
            ``"is too long to write"`` for an increment or a quote price, or
            ``"rounds down to zero at the pair's price increment"``.
    """

    def __init__(self, *, symbol: str, pair_id: str | None, field: str, reason: str) -> None:
        """Build the exception for one field, naming it in the message.

        Args:
            symbol: The symbol of the order, as the caller gave it.
            pair_id: The pair's id, or ``None`` when it isn't known.
            field: The model and field that can't be used.
            reason: Why the field can't be used.
        """
        self.symbol = symbol
        self.pair_id = pair_id
        self.field = field
        self.reason = reason
        message = f"cannot place a crypto order for {symbol!r}: {field} {reason}"
        if pair_id is not None:
            message += f" (pair {pair_id})"
        super().__init__(message)
