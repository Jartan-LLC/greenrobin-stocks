"""Creating, renaming and deleting a watchlist: one read, then exactly one write.

Each routine checks its names before its first effect, reads what the write needs (the
owner's id, or the list by its name), then sends one POST, PATCH or DELETE through the
request path, which raises every failure. None catches, logs or remembers anything.

The shared names come from their defining modules, not the sub-package root, which imports
this module while it initialises.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._watchlists.lists import check_name, list_id_of, resolve_watchlist
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._models.base import Model, build, id_field
from greenrobin_stocks._request import JSONValue, request, user_profile_url

MANAGED_LISTS_URL = "https://api.robinhood.com/midlands/lists/"


def list_url(list_id: str) -> str:
    """Return the URL of one list, which a rename or a delete sends to.

    >>> list_url("1157a000-0000-4000-8000-000000000001")
    'https://api.robinhood.com/midlands/lists/1157a000-0000-4000-8000-000000000001/'
    """
    return f"{MANAGED_LISTS_URL}{list_id}/"


class WatchlistOwner(Model):
    """The user's profile, read only for its id, a new list's owner; private.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        id: The user's id.
    """

    id: str | None = id_field()


def read_owner_id(state: ClientState) -> Routine[str]:
    """Read the user's profile and return its id, the owner a new list is created for.

    Raises:
        IncompleteResponseError: The profile has no ``id``.
    """
    reply = yield from request(state, "GET", user_profile_url())
    owner = build(WatchlistOwner, reply)
    if owner.id is None:
        raise IncompleteResponseError("id", subject=user_profile_url())
    return owner.id


def create_list(state: ClientState, name: object) -> Routine[Watchlist]:
    """Create a list named ``name``: read the owner's id, then send one POST.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
    """
    display_name = check_name(name)
    owner_id = yield from read_owner_id(state)
    reply = yield from request(
        state, "POST", MANAGED_LISTS_URL, json={"display_name": display_name, "owner": owner_id}
    )
    return build(Watchlist, reply)


def rename_list(state: ClientState, name: object, new_name: object) -> Routine[Watchlist | None]:
    """Rename the list named ``name`` to ``new_name``: read the lists, then send one PATCH.

    Raises:
        TypeError: ``name`` or ``new_name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` or ``new_name`` is empty; nothing is sent.
    """
    list_name = check_name(name)
    display_name = check_name(new_name, argument="new_name")
    watchlist = yield from resolve_watchlist(state, list_name)
    reply = yield from request(
        state,
        "PATCH",
        list_url(list_id_of(watchlist, list_name)),
        json={"display_name": display_name},
    )
    return _watchlist_or_none(reply)


def delete_list(state: ClientState, name: object) -> Routine[Watchlist | None]:
    """Delete the list named ``name``: read the lists, then send one DELETE with no body.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
    """
    list_name = check_name(name)
    watchlist = yield from resolve_watchlist(state, list_name)
    reply = yield from request(state, "DELETE", list_url(list_id_of(watchlist, list_name)))
    return _watchlist_or_none(reply)


def _watchlist_or_none(reply: JSONValue | None) -> Watchlist | None:
    # A 2xx with no body reaches here as None (R-1).
    return None if reply is None else build(Watchlist, reply)
