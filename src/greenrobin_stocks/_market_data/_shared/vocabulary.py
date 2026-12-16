"""The shared lookup vocabulary: markers, the unknown-symbol exception and the symbol input rules.

``_lookups`` re-exports the ones its ``__all__`` lists, which are exported from the package;
the rest serve this slot's sub-packages and other areas, which import them from ``_shared`` or
from the slot root.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, TypeAlias, cast

from greenrobin_stocks._core import GreenrobinStocksError

# One ticker, or several, as a lookup's ``input_symbols`` takes them.
Symbols: TypeAlias = str | Iterable[str]

# The quote prices a caller may ask for instead of the latest trade. A module-level name, so
# a method annotation that names it resolves at run time.
PriceType: TypeAlias = Literal["ask_price", "bid_price"]
# The quote fields a ``NoPrice`` can name.
PriceField: TypeAlias = Literal[PriceType, "last_trade_price"]


@dataclass(frozen=True)
class UnknownSymbol:
    """A symbol Robinhood doesn't know, in the place its record would have been.

    A lookup for several symbols returns one entry per distinct symbol asked, in the order
    asked; an unknown symbol's entry is this marker instead of a record. Keep the records
    with ``isinstance(entry, StockInstrument)`` and the like.

    Example:
        >>> from greenrobin_stocks import UnknownSymbol
        >>> UnknownSymbol("ZZZZ")
        UnknownSymbol(symbol='ZZZZ')
        >>> UnknownSymbol("ZZZZ") == UnknownSymbol("ZZZZ")
        True

    Attributes:
        symbol: The symbol as it was sent: trimmed and upper-cased.
    """

    symbol: str


@dataclass(frozen=True)
class NoPrice:
    """A known symbol whose quote has no value for the price read, in the place of that price.

    ``get_latest_price`` returns one entry per distinct symbol asked, in the order asked; a
    symbol whose quote has the price read empty or ``null`` gets this marker instead of a
    price, and the other symbols keep theirs. Keep the prices with
    ``isinstance(entry, Decimal)``.

    Example:
        >>> from greenrobin_stocks import NoPrice
        >>> NoPrice("AAPL", "bid_price")
        NoPrice(symbol='AAPL', field='bid_price')
        >>> NoPrice("AAPL", "bid_price") == NoPrice("AAPL", "bid_price")
        True

    Attributes:
        symbol: The symbol as it was sent: trimmed and upper-cased.
        field: The quote field with no value: ``"ask_price"`` or ``"bid_price"`` when
            ``price_type`` asks for it, else ``"last_trade_price"``.
    """

    symbol: str
    field: PriceField


@dataclass(frozen=True)
class NotFound:
    """An id that a lookup by instrument ids found no record for.

    Attributes:
        value: The id as the lookup sent it, lower-cased.
    """

    value: str


class UnknownSymbolError(GreenrobinStocksError):
    """Robinhood doesn't know the symbol a single-symbol lookup asked for.

    Two subclasses name several symbols: ``UnknownQuoteSymbolsError`` and
    ``UnknownSymbolsError``. ``delete_symbols_from_watchlist`` raises ``UnknownSymbolsError``
    for symbols the watchlist holds no item under, which Robinhood may know: caught as this
    class around a removal, it doesn't mean a symbol is invalid.

    Example:
        >>> from greenrobin_stocks import UnknownSymbolError
        >>> try:
        ...     rh.get_name_by_symbol("ZZZZ")
        ... except UnknownSymbolError as error:
        ...     print(error.symbol)
        ...     print(error)
        ZZZZ
        Robinhood doesn't know the symbol 'ZZZZ'

    Attributes:
        symbol: The symbol as it was sent: trimmed and upper-cased.
    """

    def __init__(self, symbol: str) -> None:
        """Build the exception for ``symbol``.

        Args:
            symbol: The symbol Robinhood doesn't know.
        """
        self.symbol = symbol
        super().__init__(f"Robinhood doesn't know the symbol {symbol!r}")


def _trimmed(symbol: str, argument: str) -> str:
    trimmed = symbol.strip().upper()
    if not trimmed:
        msg = f"{argument} is empty after trimming"
        raise ValueError(msg)
    # Robinhood reads ``?symbols=`` as a comma-separated list: a symbol holding a comma would
    # go out as several.
    if "," in trimmed:
        msg = f"{argument} holds a comma; give each symbol as its own str"
        raise ValueError(msg)
    return trimmed


def normalize_symbol(symbol: object, *, argument: str = "symbol") -> str:
    """Return one symbol trimmed and upper-cased, as it is sent.

    Args:
        symbol: The caller's symbol.
        argument: The argument's name, for the error messages.

    Returns:
        The symbol, trimmed and upper-cased.

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: ``symbol`` is empty after trimming or holds a comma.
    """
    if not isinstance(symbol, str):
        msg = f"{argument} must be a str, not {type(symbol).__name__}"
        raise TypeError(msg)
    return _trimmed(symbol, argument)


def normalize_symbols(input_symbols: object) -> list[str]:
    """Return the distinct symbols asked, trimmed and upper-cased, in first-asked order.

    A ``str`` is one symbol; any other iterable is read once, in order.

    Args:
        input_symbols: The caller's ``input_symbols``.

    Returns:
        The symbols to send; ``[]`` for an empty iterable.

    Raises:
        TypeError: ``input_symbols`` is neither a ``str`` nor iterable, or an item isn't a
            ``str``; the message names the item's position.
        ValueError: A symbol is empty after trimming or holds a comma.
    """
    if isinstance(input_symbols, str):
        return [_trimmed(input_symbols, "input_symbols")]
    if not isinstance(input_symbols, Iterable):
        msg = (
            f"input_symbols must be a str or an iterable of str, not {type(input_symbols).__name__}"
        )
        raise TypeError(msg)
    symbols: dict[str, None] = {}
    for index, item in enumerate(cast("Iterable[object]", input_symbols)):
        symbols[normalize_symbol(item, argument=f"input_symbols[{index}]")] = None
    return list(symbols)
