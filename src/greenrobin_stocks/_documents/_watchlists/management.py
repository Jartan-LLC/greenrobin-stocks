"""Creating, renaming and deleting a watchlist: one read, then exactly one write.

Each routine checks its names before its first effect, reads what the write needs (the
owner's id, or the list by its name), then sends one POST, PATCH or DELETE through the
request path, which raises every failure. None catches, logs or remembers anything.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._watchlists.lists import resolve_list_id
from greenrobin_stocks._documents._watchlists.models import Watchlist, WatchlistOwner
from greenrobin_stocks._inputs.text_input import check_text
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    request,
)
from greenrobin_stocks._request.entries import exchange, reply_record

MANAGED_LISTS_URL = "https://api.robinhood.com/midlands/lists/"
# The user's profile, whose ``id`` is the owner a new list is created for.
USER_PROFILE_URL = "https://api.robinhood.com/user/"


def list_url(list_id: str) -> str:
    """Return the URL of one list, which a rename or a delete sends to.

    >>> list_url("1157a000-0000-4000-8000-000000000001")
    'https://api.robinhood.com/midlands/lists/1157a000-0000-4000-8000-000000000001/'
    """
    return f"{MANAGED_LISTS_URL}{list_id}/"


def read_owner_id(state: ClientState) -> Routine[str]:
    """Read the user's profile and return its id, the owner a new list is created for.

    Raises:
        IncompleteResponseError: The profile has no ``id``.
    """
    reply = yield from request(state, "GET", USER_PROFILE_URL)
    owner = build(WatchlistOwner, reply)
    if owner.id is None:
        raise IncompleteResponseError("id", subject=USER_PROFILE_URL)
    return owner.id


CREATED_OUTCOME = "the watchlist may have been created, so read the lists before creating it again"


def create_list(state: ClientState, name: object) -> Routine[Watchlist]:
    """Create a list named ``name``: read the owner's id, then send one POST.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
        UnexpectedResponseError: The POST's reply has no body, isn't a JSON object, or has no
            ``id``; ``body`` is the reply, and the message ends with ``CREATED_OUTCOME``.
    """
    display_name = check_text("name", name)
    owner_id = yield from read_owner_id(state)
    answer = yield from exchange(
        state,
        "POST",
        MANAGED_LISTS_URL,
        params=None,
        json={"display_name": display_name, "owner": owner_id},
        data=None,
    )
    return reply_record(
        answer,
        lambda value: build(Watchlist, value),
        lambda watchlist: watchlist.id,
        url=MANAGED_LISTS_URL,
        record="a watchlist",
        outcome=CREATED_OUTCOME,
    )


def rename_list(state: ClientState, name: object, new_name: object) -> Routine[Watchlist | None]:
    """Rename the list named ``name`` to ``new_name``: read the lists, then send one PATCH.

    Raises:
        TypeError: ``name`` or ``new_name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` or ``new_name`` is empty; nothing is sent.
    """
    list_name = check_text("name", name)
    display_name = check_text("new_name", new_name)
    list_id = yield from resolve_list_id(state, list_name)
    reply = yield from request(
        state, "PATCH", list_url(list_id), json={"display_name": display_name}
    )
    return _watchlist_or_none(reply)


def delete_list(state: ClientState, name: object) -> Routine[Watchlist | None]:
    """Delete the list named ``name``: read the lists, then send one DELETE with no body.

    Raises:
        TypeError: ``name`` isn't a ``str``; nothing is sent.
        ValueError: ``name`` is empty; nothing is sent.
    """
    list_name = check_text("name", name)
    list_id = yield from resolve_list_id(state, list_name)
    reply = yield from request(state, "DELETE", list_url(list_id))
    return _watchlist_or_none(reply)


def _watchlist_or_none(reply: JSONValue | None) -> Watchlist | None:
    return None if reply is None else build(Watchlist, reply)
