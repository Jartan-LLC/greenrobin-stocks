"""Fundamentals for several symbols: a batched read, matched by instrument id.

A fundamentals record carries no ``symbol``, only its ``instrument`` URL, so records are
matched to the symbols sent by the instrument id in that URL, never by position.
``fundamentals_for_refs`` serves callers that already hold each symbol's instrument;
``fundamentals_for_symbols`` reads the instruments first, from the quotes.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.models import Fundamentals, fundamentals_with_symbol
from greenrobin_stocks._market_data._company.urls import FUNDAMENTALS
from greenrobin_stocks._market_data._lookups import (
    instrument_id_of_url,
    instrument_refs_for_symbols,
)
from greenrobin_stocks._market_data._shared import (
    InstrumentRef,
    Matching,
    SymbolsEndpoint,
    UnknownSymbol,
    normalize_symbols,
    read_by_symbols,
)

# The most symbols one fundamentals request carries. Robinhood caps the count: measured
# 2026-11-22, 100 accepted, 106 refused (400).
FUNDAMENTALS_BATCH = 100


def _checked_refs(refs: object) -> list[InstrumentRef]:
    if isinstance(refs, str) or not isinstance(refs, Sequence):
        msg = f"refs must be a sequence of InstrumentRef, not {type(refs).__name__}"
        raise TypeError(msg)
    distinct: dict[str, InstrumentRef] = {}
    for index, ref in enumerate(cast("Sequence[object]", refs)):
        if not isinstance(ref, InstrumentRef):
            msg = f"refs[{index}] must be an InstrumentRef, not {type(ref).__name__}"
            raise TypeError(msg)
        distinct.setdefault(ref.symbol, ref)
    return list(distinct.values())


def _symbol_by_instrument(sent: Mapping[str, str]) -> Callable[[object], str | None]:
    def read(url: object) -> str | None:
        instrument_id = instrument_id_of_url(url)
        return None if instrument_id is None else sent.get(instrument_id)

    return read


def _for_symbol(entry: Fundamentals | UnknownSymbol, symbol: str) -> Fundamentals | UnknownSymbol:
    if entry.symbol == symbol:
        return entry
    if isinstance(entry, UnknownSymbol):
        return UnknownSymbol(symbol)
    return fundamentals_with_symbol(entry.raw, symbol)


def fundamentals_for_refs(
    state: ClientState, refs: Sequence[InstrumentRef]
) -> Routine[list[Fundamentals | UnknownSymbol]]:
    """Read the fundamentals of several instruments, ``FUNDAMENTALS_BATCH`` per request.

    Each instrument id is sent once: refs that share one count once toward a request's limit,
    and each gets that instrument's entry under its own symbol.

    Args:
        state: The client's state.
        refs: Each symbol's instrument, its symbol already trimmed and upper-cased, as
            ``instrument_refs_for_symbols`` gives it; a repeated symbol keeps its first ref.

    Returns:
        One entry per distinct ref symbol, in order: its ``Fundamentals``, whose ``symbol``
        is the ref's, or ``UnknownSymbol`` for a ``null`` item and for every symbol of a
        request Robinhood answers with its all-inactive 400. ``[]`` with no request for no refs.

    Raises:
        TypeError: ``refs`` isn't a sequence of ``InstrumentRef``; nothing is sent.
        UnexpectedResponseError: A record's ``instrument`` names no instrument of its
            request, or a request's records don't match its instruments one to one.
        RequestFailedError: Any other request failure, for the whole call; no request
            follows a failed one.
    """
    return (yield from _fundamentals_of(state, _checked_refs(refs)))


def _fundamentals_of(
    state: ClientState, distinct: Sequence[InstrumentRef]
) -> Routine[list[Fundamentals | UnknownSymbol]]:
    # ``distinct`` holds refs of distinct symbols, already checked to be ``InstrumentRef``s.
    sent: dict[str, str] = {}
    for ref in distinct:
        sent.setdefault(ref.id.lower(), ref.symbol)

    def build_record(symbol: str, record: Mapping[str, Any]) -> Fundamentals:
        return fundamentals_with_symbol(record, symbol)

    entries = yield from read_by_symbols(
        state,
        SymbolsEndpoint(FUNDAMENTALS, FUNDAMENTALS_BATCH),
        list(sent.values()),
        Matching(
            field="instrument",
            read=_symbol_by_instrument(sent),
            build=build_record,
            missing=UnknownSymbol,
        ),
    )
    by_instrument = dict(zip(sent, entries, strict=True))
    return [_for_symbol(by_instrument[ref.id.lower()], ref.symbol) for ref in distinct]


def fundamentals_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[Fundamentals | UnknownSymbol]]:
    """Read the fundamentals of several symbols: ``get_fundamentals``'s routine.

    The quotes give each symbol's instrument, then the known ones are read as
    ``fundamentals_for_refs`` reads them; ``get_fundamentals`` states the request counts.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols.

    Returns:
        One entry per distinct symbol, in the order first asked: its ``Fundamentals``, or
        ``UnknownSymbol`` when either request reports it unknown. ``[]`` with no request for
        no symbols.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma; nothing is sent.
        IncompleteResponseError: A quote has no instrument or instrument id.
        UnexpectedResponseError: An answer doesn't match the symbols one to one.
        RequestFailedError: Any other request failure, for the whole call.
    """
    symbols = normalize_symbols(input_symbols)
    refs = yield from instrument_refs_for_symbols(state, symbols)
    known = [ref for ref in refs if isinstance(ref, InstrumentRef)]
    records = yield from _fundamentals_of(state, known)
    found = dict(zip((ref.symbol for ref in known), records, strict=True))
    return [found[ref.symbol] if isinstance(ref, InstrumentRef) else ref for ref in refs]
