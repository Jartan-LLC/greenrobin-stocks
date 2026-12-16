"""The watchlists' exceptions.

They are raised for a name that matches no list or several, for a list of the other kind, and
for unknown symbols.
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
        several watchlists are named 'Tech'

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


class UnknownSymbolsError(UnknownSymbolError):
    """Some of the symbols a watchlist edit was asked for can't be added or removed.

    ``post_symbols_to_watchlist`` raises it for the symbols Robinhood doesn't know, after the
    lists and the symbols' quotes are read. ``delete_symbols_from_watchlist`` raises it for the
    symbols the list holds no item under, after the lists and the list's items are read; its
    message says "the watchlist doesn't hold" them. Either way nothing is added or removed: the
    watchlist was not changed, not even for the other symbols. It derives from
    ``UnknownSymbolError``, so a caller catching ``UnknownSymbolError`` catches it too, and its
    ``symbol`` is the first of the symbols.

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
        symbols: Every symbol unknown, or not held, as normalized, in the order first asked.
        symbol: The first of them.
    """

    def __init__(self, symbols: Iterable[str], *, removal: bool = False) -> None:
        """Build the exception for the unknown, or not held, ``symbols``.

        Args:
            symbols: Every such symbol, at least one, in the order first asked.
            removal: Whether a removal raised it, for symbols the list doesn't hold.
        """
        self.symbols = tuple(symbols)
        self.symbol = self.symbols[0]
        noun = "symbol" if len(self.symbols) == 1 else "symbols"
        named = ", ".join(repr(symbol) for symbol in self.symbols)
        if removal:
            message = f"the watchlist doesn't hold the {noun} {named}; it was not changed"
        else:
            message = f"Robinhood doesn't know the {noun} {named}; the watchlist was not changed"
        # UnknownSymbolError's own message names one symbol; this one names them all.
        GreenrobinStocksError.__init__(self, message)
