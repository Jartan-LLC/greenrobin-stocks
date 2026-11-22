"""Instrument lookups: the routines behind the instrument methods, and the operations for other areas.

Each routine checks its inputs before its first request and remembers nothing. Requests go
through the request path, whose exceptions reach the caller unchanged except where an
operation marks a 404 as ``NotFound``.
"""

from collections.abc import Iterable, Mapping
from typing import Any, TypeVar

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
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import (
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
    paginate,
    request,
)

_M = TypeVar("_M", bound=Model)

_NOT_FOUND = 404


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
        ValueError: ``symbol`` is empty after trimming; nothing is sent.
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
        ValueError: ``symbol`` is empty after trimming; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        IncompleteResponseError: The instrument has no ``id``.
        UnexpectedResponseError: As ``instrument_for_symbol`` raises it.
        RequestFailedError: Any other request failure.
    """
    sent = normalize_symbol(symbol)
    instrument = yield from instrument_for_symbol(state, sent)
    if instrument.id is None:
        raise IncompleteResponseError("id", subject=sent)
    # The model reads only a hyphenated UUID into ``id``, so it is safe in a URL path.
    return instrument.id.lower()


def instruments_for_urls(
    state: ClientState, urls: Iterable[str]
) -> Routine[list[StockInstrument | NotFound]]:
    """Read the instruments of several URLs, with one request per distinct URL.

    Args:
        state: The client's state.
        urls: Instrument URLs on a Robinhood host; every one is checked before the first
            request.

    Returns:
        One entry per URL given, in order: its instrument, or ``NotFound(url)`` when
        Robinhood answers 404.

    Raises:
        TypeError: A URL isn't a ``str``; nothing is sent.
        ValueError: A URL isn't an instrument URL on a Robinhood host; nothing is sent.
        RequestFailedError: Any other request failure, for the whole call.
    """
    given = [check_instrument_url(url, argument=f"urls[{index}]") for index, url in enumerate(urls)]
    found: dict[str, StockInstrument | NotFound] = {}
    for url in dict.fromkeys(given):
        found[url] = yield from read_or_not_found(state, url, StockInstrument, missing=url)
    return [found[url] for url in given]


def read_or_not_found(
    state: ClientState, url: str, model: type[_M], *, missing: str
) -> Routine[_M | NotFound]:
    """Read the one record at ``url`` as ``model``; ``NotFound(missing)`` for a 404."""
    try:
        answer = yield from request(state, "GET", url)
    except RequestRefusedError as error:
        if error.status != _NOT_FOUND:
            raise
        return NotFound(missing)
    return build(model, answer)


def instruments_for_ids(
    state: ClientState, ids: Iterable[str]
) -> Routine[list[StockInstrument | NotFound]]:
    """Read the instruments of several ids with ``instruments/?ids=``, every page of it.

    Args:
        state: The client's state.
        ids: Instrument ids, in either case; every one is checked before the first request.

    Returns:
        One entry per id given, in order: its instrument, matched by ``id``, or
        ``NotFound(<lower-cased id>)`` when no record matches.

    Raises:
        TypeError: An id isn't a ``str``; nothing is sent.
        ValueError: An id isn't in instrument-id form; nothing is sent.
        UnexpectedResponseError: The records don't match the ids sent one to one; its
            ``body`` is every page's records and its ``status`` ``None``.
        RequestFailedError: Any request failure, for the whole call.
    """
    given = [
        check_instrument_id(value, argument=f"ids[{index}]") for index, value in enumerate(ids)
    ]
    distinct = list(dict.fromkeys(given))
    if not distinct:
        return []
    items = yield from paginate(state, INSTRUMENTS, params={"ids": ",".join(distinct)})
    try:
        entries = assemble(
            distinct, items, key=_record_id, build=_build_instrument, missing=NotFound, field="id"
        )
    except MismatchError as mismatch:
        raise UnexpectedResponseError(
            method="GET", url=INSTRUMENTS, body=items, detail=str(mismatch)
        ) from None
    found = dict(zip(distinct, entries, strict=True))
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
