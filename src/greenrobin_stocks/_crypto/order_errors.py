"""The exceptions a crypto order raises before it is sent, for account state or pair data.

Neither is a ``ValueError``, which a refused argument raises, nor a request failure: both
derive from ``GreenrobinStocksError`` alone, so a caller can handle them apart, and one
``except GreenrobinStocksError`` catches them with every other library exception.
"""

from typing import Final, Literal, TypeAlias

from greenrobin_stocks._core import GreenrobinStocksError

NO_CRYPTO_ACCOUNT = "this login has no crypto account: open one in Robinhood before trading crypto"

# The fields an UnusableCryptoDataError names; each raise site passes one of these.
ACCOUNT_ID: Final = "CryptoAccount.id"
PAIR_ID: Final = "CryptoCurrencyPair.id"
PRICE_INCREMENT: Final = "CryptoCurrencyPair.min_order_price_increment"
QUANTITY_INCREMENT: Final = "CryptoCurrencyPair.min_order_quantity_increment"
QUOTE_CURRENCY: Final = "CryptoCurrencyPair.quote_currency"
ASK_PRICE: Final = "CryptoQuote.ask_price"
BID_PRICE: Final = "CryptoQuote.bid_price"
ASSET_INCREMENT: Final = "CryptoApiTradingPair.asset_increment"
QUOTE_INCREMENT: Final = "CryptoApiTradingPair.quote_increment"

# The reasons an UnusableCryptoDataError gives for its field.
NO_ID: Final = "is absent"
ABSENT_OR_NOT_POSITIVE: Final = "is absent, zero or negative"
ROUNDS_TO_ZERO: Final = "rounds down to zero at the pair's price increment"
TOO_LONG_TO_WRITE: Final = "is too long to write"
NO_USD_PAIR: Final = "is USD on none of the pairs the symbol names"
SEVERAL_USD_PAIRS: Final = "is USD on more than one of the pairs the symbol names"

# Literal can't name a constant, so each alias restates the values above; a test holds the two
# equal.
UnusableField: TypeAlias = Literal[
    "CryptoAccount.id",
    "CryptoCurrencyPair.id",
    "CryptoCurrencyPair.min_order_price_increment",
    "CryptoCurrencyPair.min_order_quantity_increment",
    "CryptoCurrencyPair.quote_currency",
    "CryptoQuote.ask_price",
    "CryptoQuote.bid_price",
    "CryptoApiTradingPair.asset_increment",
    "CryptoApiTradingPair.quote_increment",
]
UnusableReason: TypeAlias = Literal[
    "is absent",
    "is absent, zero or negative",
    "rounds down to zero at the pair's price increment",
    "is too long to write",
    "is USD on none of the pairs the symbol names",
    "is USD on more than one of the pairs the symbol names",
]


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

    Raised by the app's crypto orders and the official Crypto Trading API's
    ``order_crypto_api_*`` methods before the order is sent, and nothing is sent after it: the
    crypto account has no id, the pairs the symbol names hold no single pair quoted in USD, the
    pair has no id or an unusable price or quantity increment, or the quote price a market order
    uses is unusable. The message names the symbol, the field, the reason and, once known, the
    pair's id, and no other value Robinhood sent.

    Attributes:
        symbol: The symbol of the order, as the caller gave it.
        crypto_id: The app pair's id once the pair is read, the ``crypto_id`` other methods
            take; ``None`` when ``field`` is ``"CryptoAccount.id"``,
            ``"CryptoCurrencyPair.quote_currency"`` or ``"CryptoCurrencyPair.id"``, and from the
            official API, whose pairs carry no id.
        field: The model and field that can't be used. From the app's orders:
            ``"CryptoAccount.id"``, ``"CryptoCurrencyPair.quote_currency"``,
            ``"CryptoCurrencyPair.id"``, ``"CryptoCurrencyPair.min_order_price_increment"``,
            ``"CryptoCurrencyPair.min_order_quantity_increment"``,
            ``"CryptoQuote.ask_price"`` or ``"CryptoQuote.bid_price"``. From the official API:
            ``"CryptoApiTradingPair.asset_increment"`` for a quantity or
            ``"CryptoApiTradingPair.quote_increment"`` for a price.
        reason: Why: ``"is absent"`` for an id, ``"is absent, zero or negative"``,
            ``"is too long to write"`` for an increment or a quote price,
            ``"rounds down to zero at the pair's price increment"``, or, for the quote
            currency, ``"is USD on none of the pairs the symbol names"`` or
            ``"is USD on more than one of the pairs the symbol names"``: orders are sized in US
            dollars, so only a pair quoted in USD can take one.
    """

    def __init__(
        self, *, symbol: str, crypto_id: str | None, field: UnusableField, reason: UnusableReason
    ) -> None:
        """Build the exception for one field, naming it in the message.

        Args:
            symbol: The symbol of the order, as the caller gave it.
            crypto_id: The pair's id, or ``None`` when it isn't known.
            field: The model and field that can't be used.
            reason: Why the field can't be used.
        """
        self.symbol = symbol
        self.crypto_id = crypto_id
        self.field = field
        self.reason = reason
        message = f"cannot place a crypto order for {symbol!r}: {field} {reason}"
        if crypto_id is not None:
            message += f" (pair {crypto_id})"
        super().__init__(message)
