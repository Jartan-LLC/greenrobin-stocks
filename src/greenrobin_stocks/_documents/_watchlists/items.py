"""The items reads: every page of one named list's items.

A stock list's items are read as ``WatchlistItem`` models, and an options watchlist's as
``OptionWatchlistItem`` models.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._watchlists.lists import ITEMS_URL, resolve_list_id_of_kind
from greenrobin_stocks._documents._watchlists.models import OptionWatchlistItem, WatchlistItem
from greenrobin_stocks._inputs.text_input import check_text
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate


def watchlist_items(state: ClientState, name: object) -> Routine[list[WatchlistItem]]:
    """Read the items of the list named ``name``: the lists, then that list's items.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
        WatchlistKindError: The list is an options watchlist; its items aren't read.
    """
    list_name = check_text("name", name)
    list_id = yield from resolve_list_id_of_kind(state, list_name, want_options=False)
    items = yield from paginate(state, ITEMS_URL, params={"list_id": list_id})
    return [build(WatchlistItem, item) for item in items]


def option_watchlist_items(state: ClientState, name: object) -> Routine[list[OptionWatchlistItem]]:
    """Read the items of the options watchlist named ``name``: the lists, then its items.

    The items are read with ``load_all_attributes=false``: Robinhood refuses an options
    watchlist's items read without it. Later pages follow each ``next`` link as given.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
        WatchlistKindError: The list isn't an options watchlist; its items aren't read.
    """
    list_name = check_text("name", name)
    list_id = yield from resolve_list_id_of_kind(state, list_name, want_options=True)
    items = yield from paginate(
        state, ITEMS_URL, params={"list_id": list_id, "load_all_attributes": "false"}
    )
    return [build(OptionWatchlistItem, item) for item in items]
