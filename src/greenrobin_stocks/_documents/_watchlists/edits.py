"""The symbol edits: add symbols to a named list, or remove them, one POST per symbol."""

from typing import Literal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._paths import check_text
from greenrobin_stocks._documents._watchlists.errors import UnknownSymbolsError, WatchlistKindError
from greenrobin_stocks._documents._watchlists.lists import (
    ITEMS_URL,
    is_option_watchlist,
    resolve_list,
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
        ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
            empty; nothing is sent.
        WatchlistKindError: The list is an options watchlist; nothing is posted.
        UnknownSymbolsError: Robinhood doesn't know some symbols; nothing is posted.
    """
    symbols = normalize_symbols(input_symbols)
    list_name = check_text("name", name)
    if not symbols:
        return []
    list_id, match = yield from resolve_list(state, list_name)
    if is_option_watchlist(match):
        raise WatchlistKindError(list_name, options=True)
    refs = yield from instrument_refs_for_symbols(state, symbols)
    unknown: list[str] = []
    known: list[InstrumentRef] = []
    for ref in refs:
        if isinstance(ref, UnknownSymbol):
            unknown.append(ref.symbol)
        else:
            known.append(ref)
    if unknown:
        raise UnknownSymbolsError(unknown)
    edits: list[WatchlistEdit | None] = []
    for ref in known:
        body: JSONValue = {
            list_id: [{"object_type": "instrument", "object_id": ref.id, "operation": operation}]
        }
        reply = yield from request(state, "POST", ITEMS_URL, json=body)
        edits.append(None if reply is None else build(WatchlistEdit, reply))
    return edits
