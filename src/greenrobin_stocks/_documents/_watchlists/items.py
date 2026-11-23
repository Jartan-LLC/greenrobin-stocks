"""The items read: one named list's items, from every page."""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._paths import check_text
from greenrobin_stocks._documents._watchlists.lists import ITEMS_URL, resolve_list_id
from greenrobin_stocks._documents._watchlists.models import WatchlistItem
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate


def watchlist_items(state: ClientState, name: str) -> Routine[list[WatchlistItem]]:
    """Read the items of the list named ``name``: the lists, then that list's items.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
    """
    check_text("name", name)
    list_id = yield from resolve_list_id(state, name)
    items = yield from paginate(state, ITEMS_URL, params={"list_id": list_id})
    return [build(WatchlistItem, item) for item in items]
