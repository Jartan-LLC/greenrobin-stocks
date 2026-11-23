"""The lookup vocabulary: markers, the unknown-symbol exception and the symbol input rules.

The names ``_lookups.__all__`` lists are exported from the package; the rest serve this
slot's sub-packages and other areas.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, TypeAlias, cast

from greenrobin_stocks._core import GreenrobinStocksError

# One ticker, or several, as a lookup's ``input_symbols`` takes them.
Symbols: TypeAlias = str | Iterable[str]

# The quote fields a ``NoPrice`` can name.
PriceField: TypeAlias = Literal["ask_price", "bid_price", "last_trade_price"]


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


@dataclass(frozen=True)
class InstrumentRef:
    """A symbol's instrument, by its id and URL.

    Attributes:
        symbol: The symbol as it was sent.
        id: The instrument's id, lower-cased.
        url: The instrument's URL as Robinhood's quote sent it, unchecked: pass it through
            ``check_instrument_url`` before sending a request to it.
    """

    symbol: str
    id: str
    url: str


class UnknownSymbolError(GreenrobinStocksError):
    """Robinhood doesn't know the symbol a single-symbol lookup asked for.

    Example:
        >>> from greenrobin_stocks import UnknownSymbolError
        >>> error = UnknownSymbolError("ZZZZ")
        >>> error.symbol
        'ZZZZ'
        >>> str(error)
        "Robinhood doesn't know the symbol 'ZZZZ'"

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

    def __reduce__(self) -> tuple[object, ...]:
        """Rebuild from the symbol, so the exception pickles and copies.

        The default rebuilds with ``cls(*args)``, which would take the message for the symbol.
        """
        return (type(self), (self.symbol,), self.__dict__)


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
