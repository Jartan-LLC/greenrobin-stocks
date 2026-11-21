"""The lookup vocabulary: markers, the two lookup exceptions and the symbol input rules.

The exported names are ``UnknownSymbol``, ``UnknownSymbolError`` and
``IncompleteResponseError``; the rest serve this slot's sub-packages and other areas.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeAlias, cast

from greenrobin_stocks._core import GreenrobinStocksError

# One ticker, or several, as a lookup's ``input_symbols`` takes them.
Symbols: TypeAlias = str | Iterable[str]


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
class NotFound:
    """A value a by-value lookup found nothing for: a URL answered 404, or an unmatched id.

    Attributes:
        value: The value as the lookup sent it: the URL as given, or the lower-cased id.
    """

    value: str


@dataclass(frozen=True)
class InstrumentRef:
    """A symbol's instrument, by its id and URL.

    Attributes:
        symbol: The symbol as it was sent.
        id: The instrument's id, lower-cased.
        url: The instrument's URL.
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


class IncompleteResponseError(GreenrobinStocksError):
    """A record in Robinhood's answer lacks a field the call needs.

    Raised for a missing name, symbol, id or price in an answer that otherwise has the
    shape the call reads; an answer of another shape, such as one without its ``results``
    list or a list that doesn't match the values sent, raises ``UnexpectedResponseError``.
    It isn't a ``RequestFailedError``: the request succeeded, and the exception has no
    method, URL, status or body. The message names the field and what was asked about,
    never a value from the answer.

    Example:
        >>> from greenrobin_stocks import IncompleteResponseError
        >>> str(IncompleteResponseError("name", subject="AAPL"))
        "Robinhood's answer for 'AAPL' has no name"
        >>> str(IncompleteResponseError("id"))
        "Robinhood's answer has no id"

    Attributes:
        field: The missing field, such as ``"name"`` or ``"id"``.
        subject: The symbol, URL or market asked about, or ``None`` when there is none.
    """

    def __init__(self, field: str, *, subject: str | None = None) -> None:
        """Build the exception for the missing ``field``.

        Args:
            field: The missing field or link name.
            subject: The symbol, URL or market asked about, if one.
        """
        self.field = field
        self.subject = subject
        about = "" if subject is None else f" for {subject!r}"
        super().__init__(f"Robinhood's answer{about} has no {field}")


def _trimmed(symbol: str, argument: str) -> str:
    trimmed = symbol.strip().upper()
    if not trimmed:
        msg = f"{argument} is empty after trimming"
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
        ValueError: ``symbol`` is empty after trimming.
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
        ValueError: A symbol is empty after trimming.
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
