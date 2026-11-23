"""The watchlists' exceptions: a name that matches no list or several, and unknown symbols."""

from collections.abc import Iterable

from greenrobin_stocks._core import GreenrobinStocksError


class UnknownWatchlistError(GreenrobinStocksError):
    """No watchlist of the login's has the name asked for.

    Raised after the lists are read, before anything else is sent. Names match a list's
    ``display_name`` exactly, letter case and spaces included.

    Example:
        >>> from greenrobin_stocks import UnknownWatchlistError
        >>> str(UnknownWatchlistError("Tech"))
        "no watchlist is named 'Tech'"

    Attributes:
        name: The name asked for.
    """

    def __init__(self, name: str) -> None:
        """Build the exception for the unknown ``name``.

        Args:
            name: The name asked for.
        """
        self.name = name
        super().__init__(f"no watchlist is named {name!r}")


class AmbiguousWatchlistError(GreenrobinStocksError):
    """Several of the login's watchlists have the name asked for, so none is picked.

    Raised after the lists are read, before anything else is sent.

    Example:
        >>> from greenrobin_stocks import AmbiguousWatchlistError
        >>> str(AmbiguousWatchlistError("Tech"))
        "several watchlists are named 'Tech'"

    Attributes:
        name: The name asked for.
    """

    def __init__(self, name: str) -> None:
        """Build the exception for the shared ``name``.

        Args:
            name: The name asked for.
        """
        self.name = name
        super().__init__(f"several watchlists are named {name!r}")


class UnknownSymbolsError(GreenrobinStocksError):
    """Robinhood doesn't know some of the symbols a watchlist edit was asked for.

    Raised after the lists and the symbols' quotes are read, before any symbol is added or
    removed: the watchlist was not changed, not even for the symbols Robinhood knows.
    Not ``UnknownSymbolError``, which a market-data read raises for one symbol.

    Example:
        >>> from greenrobin_stocks import UnknownSymbolsError
        >>> print(UnknownSymbolsError(["ZZZZ"]))
        Robinhood doesn't know the symbols 'ZZZZ'; the watchlist was not changed

    Attributes:
        symbols: Every unknown symbol, as normalized, in the order first asked.
    """

    def __init__(self, symbols: Iterable[str]) -> None:
        """Build the exception for the unknown ``symbols``.

        Args:
            symbols: Every unknown symbol, in the order first asked.
        """
        self.symbols = tuple(symbols)
        named = ", ".join(repr(symbol) for symbol in self.symbols)
        super().__init__(
            f"Robinhood doesn't know the symbols {named}; the watchlist was not changed"
        )
