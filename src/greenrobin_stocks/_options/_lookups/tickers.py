"""One ticker's lookup, with an unknown ticker given as its marker instead of an error.

The finders and the market-data reads by contract each look up several tickers in one call;
an unknown one takes its place in the result as an ``UnknownSymbol``.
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
        found = yield from lookup
    except UnknownSymbolError:
        pass
    else:
        return found
    # Built outside the handler, so no later exception carries the lookup's as context.
    return UnknownSymbol(symbol)
