"""The routines every watchlist method shares: the lists read, the name resolution and the kind.

Each routine runs over a client's ``ClientState`` and sends through the request path, which
raises every failure. None catches, logs or remembers anything.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._keys import read_key
from greenrobin_stocks._documents._watchlists.errors import (
    AmbiguousWatchlistError,
    UnknownWatchlistError,
    WatchlistKindError,
)
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import IncompleteResponseError, paginate

LISTS_URL = "https://api.robinhood.com/midlands/lists/default/"
ITEMS_URL = "https://api.robinhood.com/midlands/lists/items/"


def read_watchlists(state: ClientState) -> Routine[list[Watchlist]]:
    """Read every watchlist, from every page, in Robinhood's order."""
    items = yield from paginate(state, LISTS_URL)
    return [build(Watchlist, item) for item in items]


def is_option_watchlist(watchlist: Watchlist) -> bool:
    """Tell whether ``watchlist`` is an options watchlist: it allows option strategies only.

    >>> from greenrobin_stocks._models.base import build
    >>> is_option_watchlist(build(Watchlist, {"allowed_object_types": ["option_strategy"]}))
    True
    >>> is_option_watchlist(build(Watchlist, {"allowed_object_types": ["instrument"]}))
    False
    """
    return watchlist.raw.get("allowed_object_types") == ["option_strategy"]


def resolve_list(state: ClientState, name: str) -> Routine[tuple[str, Watchlist]]:
    """Read the lists and return the id and record of the one whose ``display_name`` is ``name``.

    The name matches exactly; the caller checks ``name`` first. Only ``display_name`` is read
    from a record before it is matched (see ``_keys``); an unreadable ``display_name`` raises.

    Raises:
        UnknownWatchlistError: No list has the name.
        AmbiguousWatchlistError: Several lists have it.
        UnreadableFieldError: A record's ``display_name`` can't be read, or the matched
            list holds a value a field can't read.
        IncompleteResponseError: The matched list has no ``id``.
    """
    items = yield from paginate(state, LISTS_URL)
    matches = [item for item in items if read_key(Watchlist, item, "display_name") == name]
    if not matches:
        raise UnknownWatchlistError(name)
    if len(matches) > 1:
        raise AmbiguousWatchlistError(name)
    match = build(Watchlist, matches[0])
    if match.id is None:
        raise IncompleteResponseError("id", subject=name)
    return match.id, match


def resolve_list_id(state: ClientState, name: str) -> Routine[str]:
    """Read the lists and return the id of the one whose ``display_name`` is exactly ``name``.

    Raises:
        As ``resolve_list``.
    """
    list_id, _ = yield from resolve_list(state, name)
    return list_id


def resolve_list_id_of_kind(state: ClientState, name: str, *, want_options: bool) -> Routine[str]:
    """Return the id of the list a read names, which must be an options watchlist or must not be.

    Args:
        state: The client's state.
        name: The list's name, already checked.
        want_options: Whether the read needs an options watchlist.

    Raises:
        WatchlistKindError: The list is of the other kind; nothing else is sent.
        Otherwise as ``resolve_list``.
    """
    list_id, match = yield from resolve_list(state, name)
    is_options = is_option_watchlist(match)
    if is_options is not want_options:
        raise WatchlistKindError(name, options=is_options)
    return list_id
