"""The symbol edits: add symbols to a named list, or remove the items it holds under them.

An addition finds each symbol's instrument through the quotes read. A removal finds what to
remove in the list's own items, so a symbol with no quote today, such as a delisted ticker's,
can still be removed.
"""

from collections.abc import Sequence
from typing import Literal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._documents._keys import read_keys
from greenrobin_stocks._documents._watchlists.errors import (
    SymbolsNotInWatchlistError,
    UnknownSymbolsError,
    WatchlistKindError,
)
from greenrobin_stocks._documents._watchlists.lists import (
    ITEMS_URL,
    is_option_watchlist,
    resolve_list,
)
from greenrobin_stocks._documents._watchlists.models import WatchlistEdit, WatchlistItem
from greenrobin_stocks._inputs.text_input import check_text
from greenrobin_stocks._market_data import (
    UnknownSymbol,
    instrument_refs_for_symbols,
    normalize_symbols,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import IncompleteResponseError, JSONValue, paginate, request


def edit_symbols(
    state: ClientState,
    input_symbols: object,
    *,
    name: object,
    operation: Literal["create", "delete"],
) -> Routine[list[WatchlistEdit | None]]:
    """Add the symbols to the list named ``name``, or remove them, one POST per target.

    The list and every symbol are resolved before the first POST: an addition's target is
    each symbol's instrument, a removal's each item the list holds under a symbol. Each POST
    is sent once; the first failure propagates, so later targets are not sent and the edits
    already accepted stay. A failure after an answered POST carries one note, added last,
    naming the symbols done (``_progress_note``).

    Raises:
        TypeError: ``input_symbols``, an item of it, or ``name`` isn't a ``str``; nothing
            is sent.
        ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
            empty; nothing is sent.
        WatchlistKindError: The list is an options watchlist; nothing is posted.
        UnknownSymbolsError: Robinhood doesn't know some symbols (an addition); nothing is
            posted.
        SymbolsNotInWatchlistError: The list holds none of some symbols (a removal); nothing
            is posted.
        IncompleteResponseError: A held item has no ``object_id``; nothing is posted.
    """
    symbols = normalize_symbols(input_symbols)
    list_name = check_text("name", name)
    if not symbols:
        return []
    list_id, match = yield from resolve_list(state, list_name)
    if is_option_watchlist(match):
        raise WatchlistKindError(list_name, options=True)
    if operation == "create":
        targets = yield from _instruments_to_add(state, symbols)
    else:
        targets = yield from _items_to_remove(state, list_id, list_name, symbols)
    edits: list[WatchlistEdit | None] = []
    answered: list[str] = []
    for symbol, object_id in targets:
        body: JSONValue = {
            list_id: [{"object_type": "instrument", "object_id": object_id, "operation": operation}]
        }
        try:
            reply = yield from request(state, "POST", ITEMS_URL, json=body)
            edits.append(None if reply is None else build(WatchlistEdit, reply))
        except Exception as error:
            note = _progress_note(answered, symbol, operation)
            if note:
                error.add_note(note)
            raise
        answered.append(symbol)
    return edits


def _progress_note(
    answered: Sequence[str], failing: str, operation: Literal["create", "delete"]
) -> str:
    """The note for a failure of ``failing``'s POST, or ``""`` when no POST was answered.

    ``answered`` holds the symbol of each answered POST, in order. The targets come grouped
    by symbol and the first failure stops the edit, so every answered symbol but ``failing``
    had all its POSTs answered. ``failing`` itself is named only as partly removed, when an
    earlier item of it was: whether its failed POST acted is what the failure says.

    Args:
        answered: The symbol of each answered POST, in order.
        failing: The symbol of the POST that failed.
        operation: ``"create"`` for an addition, ``"delete"`` for a removal.

    Returns:
        One or two sentences naming the symbols, or ``""``.
    """
    done = [symbol for symbol in dict.fromkeys(answered) if symbol != failing]
    verb = "added" if operation == "create" else "removed"
    sentences: list[str] = []
    if done:
        named = ", ".join(repr(symbol) for symbol in done)
        sentences.append(f"Already {verb} before this failure: {named}.")
    if failing in answered:
        sentences.append(f"Partly removed before this failure: {failing!r}.")
    return " ".join(sentences)


def _instruments_to_add(
    state: ClientState, symbols: Sequence[str]
) -> Routine[list[tuple[str, str]]]:
    """Each symbol with its instrument's id, from the quotes read, in the order asked.

    Raises:
        UnknownSymbolsError: Robinhood has no quote for some symbols.
    """
    refs = yield from instrument_refs_for_symbols(state, symbols)
    unknown: list[str] = []
    targets: list[tuple[str, str]] = []
    for symbol, ref in zip(symbols, refs, strict=True):
        if isinstance(ref, UnknownSymbol):
            unknown.append(ref.symbol)
        else:
            targets.append((symbol, ref.id))
    if unknown:
        raise UnknownSymbolsError(unknown)
    return targets


def _items_to_remove(
    state: ClientState, list_id: str, list_name: str, symbols: Sequence[str]
) -> Routine[list[tuple[str, str]]]:
    """Each symbol with the ``object_id`` of each item the list holds under it.

    One read of the list's items, every page. An item is held under a symbol when it is an
    instrument (the only kind the edits post) whose ``symbol``, as Robinhood sent it, equals
    the normalized symbol; an item with no symbol is held under none. The symbols come in the
    order asked and each one's items in the list's order; an ``object_id`` already taken is
    skipped, so an instrument listed twice is removed with one POST.

    Raises:
        SymbolsNotInWatchlistError: The list, named ``list_name``, holds no item under some
            symbols.
        IncompleteResponseError: A held item has no ``object_id``.
    """
    items = yield from paginate(state, ITEMS_URL, params={"list_id": list_id})
    held: dict[str, list[str | None]] = {}
    for item in items:
        keys = read_keys(WatchlistItem, item, "symbol", "object_type", "object_id")
        symbol = keys["symbol"]
        if keys["object_type"] == "instrument" and symbol is not None:
            held.setdefault(symbol, []).append(keys["object_id"])
    unheld = [symbol for symbol in symbols if symbol not in held]
    if unheld:
        raise SymbolsNotInWatchlistError(list_name, unheld)
    targets: list[tuple[str, str]] = []
    taken: set[str] = set()
    for symbol in symbols:
        for object_id in held[symbol]:
            if object_id is None:
                raise IncompleteResponseError("object_id", subject=symbol)
            if object_id not in taken:
                taken.add(object_id)
                targets.append((symbol, object_id))
    return targets
