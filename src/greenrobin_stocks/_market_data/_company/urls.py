"""The endpoints the company reads send to.

An instrument id reaches a path only as ``instrument_id_for_symbol`` returns it, in UUID
form; the news symbol is percent-encoded as one path segment, and a dot segment is refused,
so a caller's symbol can't add segments or a query or move up the path.
"""

from urllib.parse import quote

FUNDAMENTALS = "https://api.robinhood.com/fundamentals/"
HISTORICALS = "https://api.robinhood.com/quotes/historicals/"
EARNINGS = "https://api.robinhood.com/marketdata/earnings/"
EVENTS = "https://api.robinhood.com/options/events/"


def ratings_url(instrument_id: str) -> str:
    """The URL of one instrument's analyst ratings, by its id."""
    return f"https://api.robinhood.com/midlands/ratings/{instrument_id}/"


def splits_url(instrument_id: str) -> str:
    """The URL of one instrument's stock splits, by its id."""
    return f"https://api.robinhood.com/instruments/{instrument_id}/splits/"


# Kept unencoded by ``quote``, so the URL parser would read them as "this" or "up one" segment.
_DOT_SEGMENTS = (".", "..")


def news_url(symbol: str) -> str:
    """The URL of one symbol's news, the symbol percent-encoded as one path segment.

    Raises:
        ValueError: ``symbol`` is ``.`` or ``..``.
    """
    if symbol in _DOT_SEGMENTS:
        msg = "symbol can't be '.' or '..'"
        raise ValueError(msg)
    return f"https://api.robinhood.com/midlands/news/{quote(symbol, safe='')}/"
