"""The routines every watchlist method shares: the name check, the lists read, the resolution.

Each routine runs over a client's ``ClientState`` and sends through the request path, which
raises every failure. None catches, logs or remembers anything.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._keys import read_keys
from greenrobin_stocks._documents._watchlists.errors import (
    AmbiguousWatchlistError,
    UnknownWatchlistError,
)
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate

LISTS_URL = "https://api.robinhood.com/midlands/lists/default/"
ITEMS_URL = "https://api.robinhood.com/midlands/lists/items/"


def check_name(value: object, *, argument: str = "name") -> str:
    """Return ``value`` unchanged if it is a non-empty ``str``; names aren't trimmed.

    Args:
        value: The name the caller gave.
        argument: The parameter's name, for the messages.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{argument} is empty"
        raise ValueError(msg)
    return value


def read_watchlists(state: ClientState) -> Routine[list[Watchlist]]:
    """Read every watchlist, from every page, in Robinhood's order."""
    items = yield from paginate(state, LISTS_URL)
    return [build(Watchlist, item) for item in items]


def resolve_list_id(state: ClientState, name: str) -> Routine[str]:
    """Read the lists and return the id of the one whose ``display_name`` is exactly ``name``.

    Nothing is sent after the lists read. The caller checks ``name`` first. Each record's
    ``display_name`` is read by ``Watchlist``'s rule, and only the one match is built, so
    another list's record stops nothing; a record whose ``display_name`` can't be read
    raises rather than drop out.

    Raises:
        UnknownWatchlistError: No list has the name.
        AmbiguousWatchlistError: Several lists have it.
        UnreadableFieldError: A record's ``display_name`` can't be read, or the matched
            list holds a value a field can't read.
        IncompleteResponseError: The matched list has no ``id``.
    """
    items = yield from paginate(state, LISTS_URL)
    matches = [
        item for item in items if read_keys(Watchlist, item, "display_name")["display_name"] == name
    ]
    if not matches:
        raise UnknownWatchlistError(name)
    if len(matches) > 1:
        raise AmbiguousWatchlistError(name)
    match = build(Watchlist, matches[0])
    if match.id is None:
        raise IncompleteResponseError("id", subject=name)
    return match.id
