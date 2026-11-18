"""The exceptions a quote subscription raises."""

from collections.abc import Sequence

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._market_data import UnknownSymbolError


class UnknownQuoteSymbolsError(UnknownSymbolError):
    """Robinhood doesn't know one or more of the symbols a quote subscription asked for.

    Raised before any stream is opened, so nothing was subscribed, not even the symbols
    Robinhood knows. A caller catching ``UnknownSymbolError`` catches it too.

    Example:
        >>> from greenrobin_stocks import UnknownQuoteSymbolsError
        >>> error = UnknownQuoteSymbolsError(["ZZZZ", "YYYY"])
        >>> error.symbols, error.symbol
        (('ZZZZ', 'YYYY'), 'ZZZZ')
        >>> str(error)
        "Robinhood doesn't know these symbols, so nothing was subscribed: ZZZZ, YYYY"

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
        # UnknownSymbolError's own message names one symbol; this one names them all.
        GreenrobinStocksError.__init__(
            self,
            "Robinhood doesn't know these symbols, so nothing was subscribed: "
            + ", ".join(self.symbols),
        )
