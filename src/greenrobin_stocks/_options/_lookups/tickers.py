"""One ticker's lookup, with an unknown ticker given as its marker instead of an error.

The multi-ticker reads use it, so an unknown ticker takes its place in their result as an
``UnknownSymbol`` rather than failing the call.
"""

from typing import TypeVar

from greenrobin_stocks._core import Routine
from greenrobin_stocks._market_data import UnknownSymbol, UnknownSymbolError

_Found = TypeVar("_Found")


def marker_if_unknown(symbol: str, lookup: Routine[_Found]) -> Routine[_Found | UnknownSymbol]:
    """Run one ticker's lookup, giving the ticker's marker instead when it is unknown.

    Args:
        symbol: The ticker, as sent.
        lookup: The ticker's lookup, not yet started.

    Returns:
        What the lookup returns, or ``UnknownSymbol(symbol)`` when it raises
        ``UnknownSymbolError``.
    """
    try:
        return (yield from lookup)
    except UnknownSymbolError:
        return UnknownSymbol(symbol)
