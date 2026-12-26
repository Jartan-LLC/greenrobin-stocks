"""The watchlists' exceptions.

They are raised for a name that matches no list or several, for a list of the other kind, for
symbols Robinhood doesn't know, and for symbols a list doesn't hold.
"""

from collections.abc import Iterable

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._market_data import UnknownSymbolError


class UnknownWatchlistError(GreenrobinStocksError):
    """No watchlist of the login's has the name asked for.

    Raised after the lists are read, before anything else is sent. Names match a list's
    ``display_name`` exactly, letter case and spaces included.

    Example:
        >>> from greenrobin_stocks import UnknownWatchlistError
        >>> try:
        ...     rh.get_watchlist_by_name("Tech")
        ... except UnknownWatchlistError as error:
        ...     print(error.name)
        ...     print(error)
        Tech
        no watchlist is named 'Tech'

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
        >>> try:
        ...     rh.get_watchlist_by_name("Tech")
        ... except AmbiguousWatchlistError as error:
        ...     print(error.name)
        ...     print(error)
        Tech
        several watchlists are named 'Tech': rename one of them in Robinhood

    Attributes:
        name: The name asked for.
    """

    def __init__(self, name: str) -> None:
        """Build the exception for the shared ``name``.

        Args:
            name: The name asked for.
        """
        self.name = name
        super().__init__(f"several watchlists are named {name!r}: rename one of them in Robinhood")


class WatchlistKindError(GreenrobinStocksError):
    """The watchlist named isn't of the kind the method reads or edits.

    An options watchlist is a ``Watchlist`` whose ``.raw["allowed_object_types"]`` is exactly
    ``["option_strategy"]``. ``get_watchlist_by_name`` raises this for an options watchlist,
    and ``get_option_watchlist_by_name`` for a list of another kind; ``post_symbols_to_watchlist``
    and ``delete_symbols_from_watchlist`` raise it for an options watchlist, since the library
    doesn't add or remove items on one; given an empty ``input_symbols``, they send nothing,
    return ``[]`` and don't raise it. Each raises it after the lists are read, before anything
    else is sent.

    Example:
        >>> from greenrobin_stocks import WatchlistKindError
        >>> try:
        ...     rh.get_watchlist_by_name("Opts")
        ... except WatchlistKindError as error:
        ...     print((error.name, error.options))
        ...     print(error)
        ('Opts', True)
        the watchlist 'Opts' is an options watchlist; read it with get_option_watchlist_by_name (the library doesn't edit its items)
        >>> try:
        ...     rh.get_option_watchlist_by_name("Tech")
        ... except WatchlistKindError as error:
        ...     print((error.name, error.options))
        ...     print(error)
        ('Tech', False)
        the watchlist 'Tech' isn't an options watchlist; read it with get_watchlist_by_name

    Attributes:
        name: The name asked for.
        options: Whether the list named is an options watchlist.
    """

    def __init__(self, name: str, *, options: bool) -> None:
        """Build the exception for the list named ``name``.

        Args:
            name: The name asked for.
            options: Whether the list named is an options watchlist.
        """
        self.name = name
        self.options = options
        if options:
            ending = (
                "; read it with get_option_watchlist_by_name (the library doesn't edit its items)"
            )
        else:
            ending = "; read it with get_watchlist_by_name"
        kind = "is" if options else "isn't"
        super().__init__(f"the watchlist {name!r} {kind} an options watchlist{ending}")


def _the_symbols(symbols: tuple[str, ...]) -> str:
    """``symbols`` as an error message names them: "the symbol 'A'" or "the symbols 'A', 'B'"."""
    noun = "symbol" if len(symbols) == 1 else "symbols"
    return f"the {noun} {', '.join(repr(symbol) for symbol in symbols)}"


class UnknownSymbolsError(UnknownSymbolError):
    """Robinhood doesn't know some of the symbols a watchlist addition asked for.

    ``post_symbols_to_watchlist`` raises it after the lists and the symbols' quotes are read.
    Nothing is added: the watchlist was not changed, not even for the symbols Robinhood knows.
    It derives from ``UnknownSymbolError``, so a caller catching ``UnknownSymbolError`` catches
    it too, and its ``symbol`` is the first of the symbols.

    Example:
        >>> from greenrobin_stocks import UnknownSymbolsError
        >>> try:
        ...     rh.post_symbols_to_watchlist(["ZZZZ"], name="Tech")
        ... except UnknownSymbolsError as error:
        ...     print((error.symbols, error.symbol))
        ...     print(error)
        (('ZZZZ',), 'ZZZZ')
        Robinhood doesn't know the symbol 'ZZZZ'; the watchlist was not changed

    Attributes:
        symbols: Every unknown symbol, as normalized, in the order first asked.
        symbol: The first of them.
    """

    def __init__(self, symbols: Iterable[str]) -> None:
        """Build the exception for the unknown ``symbols``.

        Args:
            symbols: Every unknown symbol, at least one, in the order first asked.
        """
        self.symbols = tuple(symbols)
        self.symbol = self.symbols[0]
        # UnknownSymbolError's own message names one symbol; this one names them all.
        GreenrobinStocksError.__init__(
            self,
            f"Robinhood doesn't know {_the_symbols(self.symbols)}; the watchlist was not changed",
        )


class SymbolsNotInWatchlistError(GreenrobinStocksError):
    """The watchlist holds no item under some of the symbols a removal asked for.

    ``delete_symbols_from_watchlist`` raises it after the lists and the list's items are read.
    Nothing is removed: the watchlist was not changed, not even for the symbols it holds.
    Robinhood may know these symbols, so it isn't an ``UnknownSymbolError``, and
    ``except UnknownSymbolError`` doesn't catch it.

    Example:
        >>> from greenrobin_stocks import SymbolsNotInWatchlistError
        >>> try:
        ...     rh.delete_symbols_from_watchlist(["TSLA"], name="Tech")
        ... except SymbolsNotInWatchlistError as error:
        ...     print((error.name, error.symbols))
        ...     print(error)
        ('Tech', ('TSLA',))
        the watchlist 'Tech' doesn't hold the symbol 'TSLA'; it was not changed

    Attributes:
        name: The list's name, as asked.
        symbols: Every symbol the list doesn't hold, as normalized, in the order first asked.
    """

    def __init__(self, name: str, symbols: Iterable[str]) -> None:
        """Build the exception for the list named ``name`` and the ``symbols`` it doesn't hold.

        Args:
            name: The list's name, as asked.
            symbols: Every such symbol, at least one, in the order first asked.
        """
        self.name = name
        self.symbols = tuple(symbols)
        super().__init__(
            f"the watchlist {name!r} doesn't hold {_the_symbols(self.symbols)}; it was not changed"
        )
