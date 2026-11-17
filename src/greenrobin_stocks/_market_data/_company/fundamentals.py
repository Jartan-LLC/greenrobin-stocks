"""Fundamentals for several symbols: one batched read, matched by instrument id.

A fundamentals record carries no ``symbol``, only its ``instrument`` URL, so records are
matched to the symbols sent by the instrument id in that URL, never by position (ruling
R-30). ``fundamentals_for_refs`` serves callers that already hold each symbol's
instrument; ``fundamentals_for_symbols`` reads the instruments first, from one quotes
request. Neither remembers anything.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.models import Fundamentals, fundamentals_with_symbol
from greenrobin_stocks._market_data._company.urls import FUNDAMENTALS
from greenrobin_stocks._market_data._lookups import (
    InstrumentRef,
    UnknownSymbol,
    instrument_refs_for_symbols,
    normalize_symbols,
    read_by_symbols,
)

_INSTRUMENT_PATH = re.compile(r"/instruments/([^/]+)/?")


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


def _instrument_id(record: Mapping[str, Any]) -> str | None:
    value = record.get("instrument")
    if not isinstance(value, str):
        return None
    try:
        path = httpx2.URL(value).path
    except httpx2.InvalidURL:
        return None
    match = _INSTRUMENT_PATH.fullmatch(path)
    return match.group(1).lower() if match else None


def _symbol_by_instrument(
    refs: list[InstrumentRef],
) -> Callable[[Mapping[str, Any]], str | None]:
    symbols = {ref.id.lower(): ref.symbol for ref in refs}

    def key(record: Mapping[str, Any]) -> str | None:
        instrument_id = _instrument_id(record)
        return None if instrument_id is None else symbols.get(instrument_id)

    return key


def fundamentals_for_refs(
    state: ClientState, refs: Sequence[InstrumentRef]
) -> Routine[list[Fundamentals | UnknownSymbol]]:
    """Read the fundamentals of several instruments, with one ``fundamentals/?symbols=`` request.

    Args:
        state: The client's state.
        refs: Each symbol's instrument; a repeated symbol keeps its first ref. Checked
            before the request.

    Returns:
        One entry per distinct ref symbol, in order: its ``Fundamentals``, whose ``symbol``
        is the ref's, or ``UnknownSymbol`` for a ``null`` item and for every symbol when
        Robinhood answers that all are inactive. ``[]`` with no request for no refs.

    Raises:
        TypeError: ``refs`` isn't a sequence of ``InstrumentRef``; nothing is sent.
        IncompleteResponseError: A record's ``instrument`` names no ref's instrument
            (field ``instrument``), or the records don't match the refs one to one.
        RequestFailedError: Any other request failure, for the whole call.
    """
    distinct = _checked_refs(refs)
    key = _symbol_by_instrument(distinct)

    def build_record(record: Mapping[str, Any]) -> Fundamentals:
        # The batched read built only records whose key named a symbol sent.
        return fundamentals_with_symbol(record, cast("str", key(record)))

    return (
        yield from read_by_symbols(
            state,
            FUNDAMENTALS,
            [ref.symbol for ref in distinct],
            key=key,
            build=build_record,
            field="instrument",
        )
    )


def fundamentals_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[Fundamentals | UnknownSymbol]]:
    """Read the fundamentals of several symbols: ``get_fundamentals``'s routine.

    One quotes request reads each symbol's instrument, then one fundamentals request reads
    the known ones: two requests for any number of symbols, one when none is known.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols.

    Returns:
        One entry per distinct symbol, in the order first asked: its ``Fundamentals``, or
        ``UnknownSymbol`` when either request reports it unknown. ``[]`` with no request for
        no symbols.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming; nothing is sent.
        IncompleteResponseError: An answer doesn't match the symbols one to one, or a quote
            has no instrument.
        RequestFailedError: Any other request failure, for the whole call.
    """
    symbols = normalize_symbols(input_symbols)
    if not symbols:
        return []
    refs = yield from instrument_refs_for_symbols(state, symbols)
    known = [ref for ref in refs if isinstance(ref, InstrumentRef)]
    found: dict[str, Fundamentals | UnknownSymbol] = {}
    if known:
        records = yield from fundamentals_for_refs(state, known)
        found = dict(zip((ref.symbol for ref in known), records, strict=True))
    return [found[ref.symbol] if isinstance(ref, InstrumentRef) else ref for ref in refs]
