"""The items read: one named list's items, from every page."""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._watchlists.lists import (
    ITEMS_URL,
    check_name,
    list_id_of,
    resolve_watchlist,
)
from greenrobin_stocks._documents._watchlists.models import WatchlistItem
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate


def watchlist_items(state: ClientState, name: str) -> Routine[list[WatchlistItem]]:
    """Read the items of the list named ``name``: the lists, then that list's items.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
    """
    check_name(name)
    watchlist = yield from resolve_watchlist(state, name)
    items = yield from paginate(state, ITEMS_URL, params={"list_id": list_id_of(watchlist, name)})
    return [build(WatchlistItem, item) for item in items]
