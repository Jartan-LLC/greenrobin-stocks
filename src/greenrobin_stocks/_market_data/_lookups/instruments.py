"""Instrument lookups: the routines behind the instrument methods, and operations for other areas.

Each routine checks its inputs before its first request. Requests go through the request
path, whose exceptions reach the caller unchanged.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._lookups.checks import (
    check_instrument_id,
    check_instrument_url,
)
from greenrobin_stocks._market_data._lookups.models import StockInstrument
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS
from greenrobin_stocks._market_data._shared import (
    Matching,
    NotFound,
    SymbolsEndpoint,
    UnknownSymbol,
    UnknownSymbolError,
    assemble,
    normalize_symbol,
    normalize_symbols,
    read_by_symbols,
    record_symbol,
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

# The most symbols one ``instruments/?symbols=`` request carries: the largest list seen
# answered in full (``?symbols=AAPL,MSFT``, 2026-11-23 and 2026-12-01: exactly the two asked,
# no ``next``). A larger list is unproven, and one cut short by an unknown cap would read as
# unknown symbols.
INSTRUMENT_SYMBOLS_BATCH = 2


def _unexpected_instruments(answer: object, detail: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(method="GET", url=INSTRUMENTS, body=answer, detail=detail)


def _instrument_or_none(state: ClientState, symbol: str) -> Routine[StockInstrument | None]:
    """Read ``symbol``'s instrument with one ``instruments/?symbol=`` request; ``None`` if none."""
    answer = yield from request(state, "GET", INSTRUMENTS, params={"symbol": symbol})
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unexpected_instruments(answer, "the answer has no results list")
    if len(results) > 1:
        raise _unexpected_instruments(answer, "the answer holds more than one instrument")
    if not results:
        return None
    record = results[0]
    if not isinstance(record, dict):
        raise _unexpected_instruments(answer, "a result isn't an object")
    return build(StockInstrument, record)


def _build_instrument(_sent: str, item: Mapping[str, Any]) -> StockInstrument:
    return build(StockInstrument, item)


def _read_id(value: object) -> str | None:
    # Lower-cased as the ids sent are, since the model reads an id in either case.
    return value.lower() if isinstance(value, str) else None


_BY_ID = Matching(field="id", read=_read_id, build=_build_instrument, missing=NotFound)
# Robinhood may leave an unknown symbol out of a ``?symbols=`` answer as well as answer it
# ``null``; either reads as unknown.
_BY_SYMBOL = Matching(
    field="symbol",
    read=record_symbol,
    build=_build_instrument,
    missing=UnknownSymbol,
    omitted_is_missing=True,
)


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
        UnreadableFieldError: The instrument can't be read.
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
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a batch's records don't match its ids one to one, when its ``body`` is
            every page's records of that batch and its ``status`` ``None``.
        RequestFailedError: Any request failure, for the whole call.
        UnreadableFieldError: Robinhood answered with a value a field can't read.
    """
    given = [
        check_instrument_id(value, argument=f"ids[{index}]") for index, value in enumerate(ids)
    ]
    distinct = list(dict.fromkeys(given))
    found: dict[str, StockInstrument | NotFound] = {}
    for start in range(0, len(distinct), INSTRUMENTS_BATCH):
        chunk = distinct[start : start + INSTRUMENTS_BATCH]
        items = yield from paginate(state, INSTRUMENTS, params={"ids": ",".join(chunk)})
        entries = assemble(chunk, items, _BY_ID, url=INSTRUMENTS, body=items)
        found.update(zip(chunk, entries, strict=True))
    return [found[value] for value in given]


def instruments_by_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[StockInstrument | UnknownSymbol]]:
    """``get_instruments_by_symbols``: ``?symbols=`` batches of ``INSTRUMENT_SYMBOLS_BATCH``."""
    symbols = normalize_symbols(input_symbols)
    endpoint = SymbolsEndpoint(INSTRUMENTS, INSTRUMENT_SYMBOLS_BATCH)
    return (yield from read_by_symbols(state, endpoint, symbols, _BY_SYMBOL))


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
        msg = "query must not be empty or blank"
        raise ValueError(msg)
    items = yield from paginate(state, INSTRUMENTS, params={"query": sent})
    return [build(StockInstrument, item) for item in items]
