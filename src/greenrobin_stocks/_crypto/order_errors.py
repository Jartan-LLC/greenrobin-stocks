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

    It derives from ``GreenrobinStocksError`` only, so one ``except GreenrobinStocksError``
    catches it; it is neither a ``ValueError`` nor a ``RequestFailedError``.
    """

    def __init__(self) -> None:
        """Build the exception, with its fixed message."""
        super().__init__(NO_CRYPTO_ACCOUNT)


class UnusableCryptoDataError(GreenrobinStocksError):
    """Robinhood's account, pair or quote data can't place the crypto order asked for.

    Raised by the crypto order methods before the order is sent, and nothing is sent after
    it, when the crypto account has no id, when the pair has no id or a price or quantity
    increment that is absent, zero or negative, or too long to write (more than 100 digits
    before or after the decimal point, trailing zeros dropped), or when the quote price a
    market order uses (the ask for a buy, the bid for a sell) is absent, zero or negative,
    or too long to write, or is a bid that rounds down to zero at the pair's price
    increment. A pair's increment is checked after the pairs read, before any quote read.

    The message names the symbol, the field, the reason and, once known, the pair's id; that
    id is the only value Robinhood sent it holds, never a price, quantity or reply body. It
    derives from ``GreenrobinStocksError`` only, so one
    ``except GreenrobinStocksError`` catches it; it is neither a ``ValueError`` nor a
    ``RequestFailedError``.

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
