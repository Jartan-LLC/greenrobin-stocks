"""The symbol edits: add symbols to a named list, or remove them, one POST per symbol."""

from typing import Literal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._watchlists.errors import UnknownSymbolsError
from greenrobin_stocks._documents._watchlists.lists import (
    ITEMS_URL,
    check_name,
    list_id_of,
    resolve_watchlist,
)
from greenrobin_stocks._documents._watchlists.models import WatchlistEdit
from greenrobin_stocks._market_data import (
    InstrumentRef,
    UnknownSymbol,
    instrument_refs_for_symbols,
    normalize_symbols,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, request


def edit_symbols(
    state: ClientState,
    input_symbols: object,
    *,
    name: object,
    operation: Literal["create", "delete"],
) -> Routine[list[WatchlistEdit | None]]:
    """Add the symbols to the list named ``name``, or remove them, one POST per symbol.

    The list and every symbol are resolved before the first POST. Each POST is sent once;
    the first failure propagates, so later symbols are not sent and the edits already
    accepted stay.

    Raises:
        TypeError: ``input_symbols``, an item of it, or ``name`` isn't a ``str``; nothing
            is sent.
        ValueError: A symbol is empty after trimming, or ``name`` is empty; nothing is
            sent.
        UnknownSymbolsError: Robinhood doesn't know some symbols; nothing is posted.
    """
    symbols = normalize_symbols(input_symbols)
    list_name = check_name(name)
    if not symbols:
        return []
    watchlist = yield from resolve_watchlist(state, list_name)
    list_id = list_id_of(watchlist, list_name)
    refs = yield from instrument_refs_for_symbols(state, symbols)
    unknown = [ref.symbol for ref in refs if isinstance(ref, UnknownSymbol)]
    if unknown:
        raise UnknownSymbolsError(unknown)
    known = [ref for ref in refs if isinstance(ref, InstrumentRef)]
    edits: list[WatchlistEdit | None] = []
    for ref in known:
        body: JSONValue = {
            list_id: [{"object_type": "instrument", "object_id": ref.id, "operation": operation}]
        }
        reply = yield from request(state, "POST", ITEMS_URL, json=body)
        edits.append(None if reply is None else build(WatchlistEdit, reply))
    return edits
