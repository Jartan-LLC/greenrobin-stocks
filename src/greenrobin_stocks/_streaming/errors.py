"""The exceptions a quote subscription raises."""

from collections.abc import Sequence
from typing import Final, Literal, TypeAlias

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._market_data import UnknownSymbolError


class UnknownQuoteSymbolsError(UnknownSymbolError):
    """Robinhood doesn't know one or more of the symbols a quote subscription asked for.

    Raised before any stream is opened, so nothing was subscribed, not even the symbols
    Robinhood knows. A caller catching ``UnknownSymbolError`` catches it too.

    Example:
        >>> from greenrobin_stocks import UnknownQuoteSymbolsError
        >>> try:
        ...     rh.stream_quotes(["ZZZZ", "YYYY"])
        ... except UnknownQuoteSymbolsError as error:
        ...     print((error.symbols, error.symbol))
        ...     print(error)
        (('ZZZZ', 'YYYY'), 'ZZZZ')
        Robinhood doesn't know the symbols 'ZZZZ', 'YYYY'; nothing was subscribed

    Attributes:
        symbols: Every unknown symbol, trimmed and upper-cased, in the order first asked.
        symbol: The first of them.
    """

    def __init__(self, symbols: Sequence[str]) -> None:
        """Build the exception for the unknown ``symbols``.

        Args:
            symbols: The symbols Robinhood doesn't know, at least one, in the order asked.
        """
        self.symbols = tuple(symbols)
        self.symbol = self.symbols[0]
        noun = "symbol" if len(self.symbols) == 1 else "symbols"
        named = ", ".join(repr(symbol) for symbol in self.symbols)
        # UnknownSymbolError's own message names one symbol; this one names them all.
        GreenrobinStocksError.__init__(
            self, f"Robinhood doesn't know the {noun} {named}; nothing was subscribed"
        )


# Also how a ConnectionFailedError ends when the connection is lost while the stream opens.
CONNECTION_LOST: Final = "the connection was lost"

How: TypeAlias = Literal["robinhood", "lost", "session", "refused", "unreadable", "oversized"]

# The ends where Robinhood sent what the library doesn't expect, so the message asks for a report.
_REPORTED_PHRASES: dict[How, str] = {
    "unreadable": "Robinhood sent a message the library can't read",
    "oversized": "Robinhood sent a message larger than the library reads",
}
_PHRASES: dict[How, str] = {
    "robinhood": "Robinhood ended it",
    "lost": CONNECTION_LOST,
    "session": (
        "the session no longer authorizes the stream;"
        " subscribing again renews the session if Robinhood refuses its access token"
    ),
    "refused": "Robinhood refused a message",
    **_REPORTED_PHRASES,
}
_REPORT_ANSWER = (
    "Robinhood may have changed its API: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)
# dxLink's ERROR types; the message names any other as UNKNOWN.
_ERROR_TYPES = frozenset(
    {"UNSUPPORTED_PROTOCOL", "TIMEOUT", "UNAUTHORIZED", "INVALID_MESSAGE", "BAD_ACTION", "UNKNOWN"}
)


class QuoteStreamError(GreenrobinStocksError):
    """A quote stream ended without the caller stopping it; catch it to handle both kinds.

    The kinds are ``QuoteStreamEndedError`` and ``QuoteStreamTimeoutError``. Either way the
    connection is closed, and the library never reconnects. An update whose field can't be
    read ends the stream with ``UnreadableFieldError`` instead, which isn't one, and a failure
    while the stream opens can raise a ``RequestFailedError`` instead, as ``stream_quotes``
    says.
    """


class QuoteStreamEndedError(QuoteStreamError):
    """A quote stream ended without the caller stopping it; its connection is closed.

    The library never reconnects or resubscribes. The message says how the stream ended, with
    the close code and, for a refused message, dxLink's error type; for a message the library
    can't read or one too large, it ends by saying Robinhood may have changed its API and where
    to report it. It never holds Robinhood's own text, which is in ``reason``, with the client's
    access token and stream token masked.

    Example:
        >>> from greenrobin_stocks import QuoteStreamEndedError
        >>> try:
        ...     with rh.stream_quotes(["AAPL"]) as quotes:
        ...         for update in quotes:
        ...             print(update.symbol)
        ... except QuoteStreamEndedError as error:
        ...     print(error.how, error.code, error.reason)
        ...     print(error)
        robinhood 1011 synthetic
        the quote stream ended: Robinhood ended it, close code 1011

    Attributes:
        how: How the stream ended: ``"robinhood"`` (Robinhood closed the connection or the
            channel), ``"lost"`` (the connection failed; the transport error is the
            ``__cause__``), ``"session"`` (the session no longer authorizes the stream, as
            after a refresh rotated it), ``"refused"`` (Robinhood refused a message, dxLink's
            ``ERROR``), ``"unreadable"`` (Robinhood sent a message the library can't
            read) or ``"oversized"`` (Robinhood sent a message over the 1 MiB the library
            reads in one message).
        code: The close code Robinhood sent, or ``None``. A frame the WebSocket layer can't
            parse reads as a close too, with that layer's code, such as 1002 or 1007.
        reason: Robinhood's own text, credentials masked: the close reason, or a refused
            message's error type and message; ``""`` when there is none. For a frame the
            WebSocket layer can't parse, it holds that layer's text.
    """

    def __init__(
        self, how: How, *, code: int | None = None, reason: str = "", error: str | None = None
    ) -> None:
        """Build the exception and its message.

        Args:
            how: How the stream ended.
            code: The close code Robinhood sent, if any.
            reason: Robinhood's own text, already masked.
            error: A refused message's dxLink error type, named in the message.
        """
        self.how = how
        self.code = code
        self.reason = reason
        message = f"the quote stream ended: {_PHRASES[how]}"
        if code is not None:
            message += f", close code {code}"
        if error is not None:
            message += f", error {error if error in _ERROR_TYPES else 'UNKNOWN'}"
        if how in _REPORTED_PHRASES:
            message += f"; {_REPORT_ANSWER}"
        super().__init__(message)


class QuoteStreamTimeoutError(QuoteStreamError):
    """A quote stream showed no sign of life for too long; its connection is closed.

    Raised once no message of any kind, keepalives included, has arrived for ``seconds``; a
    quiet market doesn't raise it while Robinhood's keepalives arrive. It is not a
    ``QuoteStreamEndedError``; ``QuoteStreamError`` catches both. The library never
    reconnects.

    Example:
        >>> from greenrobin_stocks import QuoteStreamTimeoutError
        >>> try:
        ...     with rh.stream_quotes(["AAPL"]) as quotes:
        ...         for update in quotes:
        ...             print(update.symbol)
        ... except QuoteStreamTimeoutError as error:
        ...     print(error.seconds)
        ...     print(error)
        150
        the quote stream showed no sign of life for 150 seconds

    Attributes:
        seconds: How long the stream was silent before this was raised.
    """

    def __init__(self, seconds: int) -> None:
        """Build the exception for a stream silent for ``seconds``.

        Args:
            seconds: The silent-stream bound that passed.
        """
        self.seconds = seconds
        super().__init__(f"the quote stream showed no sign of life for {seconds} seconds")
