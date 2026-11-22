"""Instrument lookups: the routines behind the instrument methods, and operations for other areas.

Each routine checks its inputs before its first request and remembers nothing. Requests go
through the request path, whose exceptions reach the caller unchanged.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._lookups.assembly import MismatchError, assemble
from greenrobin_stocks._market_data._lookups.checks import (
    check_instrument_id,
    check_instrument_url,
)
from greenrobin_stocks._market_data._lookups.models import StockInstrument
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS
from greenrobin_stocks._market_data._lookups.vocabulary import (
    NotFound,
    UnknownSymbol,
    UnknownSymbolError,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import (
    IncompleteResponseError,
    UnexpectedResponseError,
    paginate,
    request,
)

# The most ids one ``instruments/?ids=`` request carries. Robinhood caps the count, not the
# URL's length: measured 2026-11-22, 75 accepted, 81 refused (400), a URL of only 3.2 KB.
INSTRUMENTS_BATCH = 75


def _instrument_or_none(state: ClientState, symbol: str) -> Routine[StockInstrument | None]:
    """Read ``symbol``'s instrument with one ``instruments/?symbol=`` request; ``None`` if none."""
    answer = yield from request(state, "GET", INSTRUMENTS, params={"symbol": symbol})
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise UnexpectedResponseError(
            method="GET", url=INSTRUMENTS, body=answer, detail="no results list"
        )
    if len(results) > 1:
        raise UnexpectedResponseError(
            method="GET", url=INSTRUMENTS, body=answer, detail="more than one instrument"
        )
    if not results:
        return None
    record = results[0]
    if not isinstance(record, dict):
        raise UnexpectedResponseError(
            method="GET", url=INSTRUMENTS, body=answer, detail="a result isn't an object"
        )
    return build(StockInstrument, record)


def _build_instrument(item: Mapping[str, Any]) -> StockInstrument:
    return build(StockInstrument, item)


def _name(instrument: StockInstrument, subject: str) -> str:
    name = instrument.simple_name or instrument.name
    if name is None:
        raise IncompleteResponseError("name", subject=subject)
    return name


def instrument_for_symbol(state: ClientState, symbol: str) -> Routine[StockInstrument]:
    """Read one symbol's instrument record, with one request.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The instrument.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        UnexpectedResponseError: The answer has no ``results`` list, more than one
            instrument, or a result that isn't an object; its ``body`` is the answer and its
            ``status`` ``None``.
        RequestFailedError: Any other request failure.
    """
    sent = normalize_symbol(symbol)
    instrument = yield from _instrument_or_none(state, sent)
    if instrument is None:
        raise UnknownSymbolError(sent)
    return instrument


def instrument_id_for_symbol(state: ClientState, symbol: str) -> Routine[str]:
    """Read one symbol's instrument id, with one request.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The instrument's id, lower-cased.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        IncompleteResponseError: The instrument has no ``id``.
        UnexpectedResponseError: As ``instrument_for_symbol`` raises it.
        RequestFailedError: Any other request failure.
    """
    sent = normalize_symbol(symbol)
    instrument = yield from instrument_for_symbol(state, sent)
    if instrument.id is None:
        raise IncompleteResponseError("id", subject=sent)
    return instrument.id.lower()


def instruments_for_ids(
    state: ClientState, ids: Iterable[str]
) -> Routine[list[StockInstrument | NotFound]]:
    """Read the instruments of several ids, ``INSTRUMENTS_BATCH`` per ``instruments/?ids=``.

    Each distinct id is sent once, in the order first asked, and every page of each batch's
    answer is read. The batches go out one after another, and none follows a batch that
    fails.

    Args:
        state: The client's state.
        ids: Instrument ids, in either case; every one is checked before the first request.

    Returns:
        One entry per id given, in order: its instrument, matched by ``id``, or
        ``NotFound(<lower-cased id>)`` when no record matches.

    Raises:
        TypeError: An id isn't a ``str``; nothing is sent.
        ValueError: An id isn't in instrument-id form; nothing is sent.
        UnexpectedResponseError: A batch's records don't match its ids one to one; its
            ``body`` is every page's records of that batch and its ``status`` ``None``.
        RequestFailedError: Any request failure, for the whole call.
    """
    given = [
        check_instrument_id(value, argument=f"ids[{index}]") for index, value in enumerate(ids)
    ]
    distinct = list(dict.fromkeys(given))
    found: dict[str, StockInstrument | NotFound] = {}
    for start in range(0, len(distinct), INSTRUMENTS_BATCH):
        chunk = distinct[start : start + INSTRUMENTS_BATCH]
        items = yield from paginate(state, INSTRUMENTS, params={"ids": ",".join(chunk)})
        try:
            entries = assemble(
                chunk, items, key=_record_id, build=_build_instrument, missing=NotFound, field="id"
            )
        except MismatchError as mismatch:
            raise UnexpectedResponseError(
                method="GET", url=INSTRUMENTS, body=items, detail=str(mismatch)
            ) from None
        found.update(zip(chunk, entries, strict=True))
    return [found[value] for value in given]


def _record_id(item: Mapping[str, Any]) -> str | None:
    # Lower-cased as the ids sent are, since the model reads an id in either case.
    value = item.get("id")
    return value.lower() if isinstance(value, str) else None


def instruments_by_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[StockInstrument | UnknownSymbol]]:
    """``get_instruments_by_symbols``: one request per distinct symbol, unknowns marked."""
    entries: list[StockInstrument | UnknownSymbol] = []
    for symbol in normalize_symbols(input_symbols):
        instrument = yield from _instrument_or_none(state, symbol)
        entries.append(UnknownSymbol(symbol) if instrument is None else instrument)
    return entries


def instrument_by_url(state: ClientState, url: str) -> Routine[StockInstrument]:
    """``get_instrument_by_url``: one request; any failure, a 404 included, raises."""
    checked = check_instrument_url(url)
    answer = yield from request(state, "GET", checked)
    return build(StockInstrument, answer)


def name_by_symbol(state: ClientState, symbol: str) -> Routine[str]:
    """``get_name_by_symbol``: the instrument's ``simple_name``, else its ``name``."""
    sent = normalize_symbol(symbol)
    instrument = yield from instrument_for_symbol(state, sent)
    return _name(instrument, sent)


def name_by_url(state: ClientState, url: str) -> Routine[str]:
    """``get_name_by_url``: the instrument's ``simple_name``, else its ``name``."""
    instrument = yield from instrument_by_url(state, url)
    return _name(instrument, url)


def symbol_by_url(state: ClientState, url: str) -> Routine[str]:
    """``get_symbol_by_url``: the instrument's ``symbol``."""
    instrument = yield from instrument_by_url(state, url)
    if instrument.symbol is None:
        raise IncompleteResponseError("symbol", subject=url)
    return instrument.symbol


def search_instruments(state: ClientState, query: object) -> Routine[list[StockInstrument]]:
    """``find_instrument_data``: every page of ``instruments/?query=``, the query trimmed."""
    if not isinstance(query, str):
        msg = f"query must be a str, not {type(query).__name__}"
        raise TypeError(msg)
    sent = query.strip()
    if not sent:
        msg = "query is empty after trimming"
        raise ValueError(msg)
    items = yield from paginate(state, INSTRUMENTS, params={"query": sent})
    return [build(StockInstrument, item) for item in items]
