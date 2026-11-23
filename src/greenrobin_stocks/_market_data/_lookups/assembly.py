"""Batched assembly: a list answer matched to the values sent, one entry per value.

Also the batched symbol read: ``?symbols=`` requests of at most the size each caller gives,
each answer assembled so.
"""

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any, TypeVar, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._lookups.vocabulary import UnknownSymbol
from greenrobin_stocks._request import RequestRefusedError, UnexpectedResponseError, request

_T = TypeVar("_T")
_M = TypeVar("_M")

_BAD_REQUEST = 400
_NO_PARAMS: Mapping[str, str] = MappingProxyType({})


def assemble(  # noqa: PLR0913 -- what to match, how to key, build and mark it, the error, the field
    sent: list[str],
    results: object,
    *,
    key: Callable[[Mapping[str, Any]], str | None],
    build: Callable[[str, Mapping[str, Any]], _T],
    missing: Callable[[str], _M],
    url: str,
    body: object,
    field: str = "symbol",
) -> list[_T | _M]:
    """Match ``results`` to the distinct values sent, by key, never by position.

    Args:
        sent: The distinct values sent, normalized: symbols upper-cased, ids lower-cased.
        results: The answer's ``results``, one item per value sent; a ``None`` item is
            Robinhood's report of a value it has no record for.
        key: Maps an item to the value it answers, or ``None`` when it names none.
        build: Turns a value sent and the item matched to it into its record.
        missing: Makes the marker for a value no item matches.
        url: The URL ``results`` was read from with a GET, for the error.
        body: What the error's ``body`` holds: the answer, or the records read from it.
        field: The item field ``key`` reads, named when an item doesn't match.

    Returns:
        One entry per value sent, in order: its record, or its marker.

    Raises:
        UnexpectedResponseError: ``results`` isn't a list as long as ``sent``; or an item
            isn't an object, or its ``field`` names no value, a value not sent or one
            already matched. Its ``body`` is ``body`` and its ``status`` ``None``; its
            message holds no value from the answer.
    """
    if not isinstance(results, list):
        raise _mismatch(url, body, "no results list")
    if len(cast("list[object]", results)) != len(sent):
        raise _mismatch(url, body, "results don't match the values sent one to one")
    wanted = set(sent)
    matched: dict[str, Mapping[str, Any]] = {}
    for item in cast("list[object]", results):
        if item is None:
            continue
        if not isinstance(item, Mapping):
            raise _mismatch(url, body, "a result isn't an object")
        record = cast("Mapping[str, Any]", item)
        value = key(record)
        if value is None or value not in wanted:
            raise _mismatch(url, body, f"a result's {field} matches no value sent")
        if value in matched:
            raise _mismatch(url, body, f"two results have the same {field}")
        matched[value] = record
    return [build(value, matched[value]) if value in matched else missing(value) for value in sent]


def read_by_symbols(  # noqa: PLR0913 -- the read, its batch, assemble's callbacks and field, params
    state: ClientState,
    url: str,
    symbols: list[str],
    *,
    batch: int,
    key: Callable[[Mapping[str, Any]], str | None],
    build: Callable[[str, Mapping[str, Any]], _T],
    field: str = "symbol",
    params: Mapping[str, str] = _NO_PARAMS,
) -> Routine[list[_T | UnknownSymbol]]:
    """Read several symbols with ``GET <url>?symbols=``, at most ``batch`` per request.

    The batches go out one after another, in the order of ``symbols``, and none follows a
    batch that fails. Each answer is matched to its own batch's symbols by ``key``, never by
    position. Robinhood answers a ``results`` list with a ``null`` item for a symbol it has
    no record of, or, when every symbol of a request is inactive, a 400 whose body is
    exactly ``{"inactive_instruments": [...]}``; both are read as ``UnknownSymbol`` entries.

    Args:
        state: The client's state.
        url: The batched endpoint.
        symbols: The distinct symbols to send, normalized.
        batch: The most symbols one request carries.
        key: Maps a result item to the symbol it answers, or ``None`` when it names none.
        build: Turns a value sent and the item matched to it into its record.
        field: The item field ``key`` reads, named when an item doesn't match.
        params: Query entries sent beside ``symbols``, with every batch.

    Returns:
        One entry per symbol, in order: its record, or ``UnknownSymbol``. ``[]`` with no
        request for no symbols.

    Raises:
        UnexpectedResponseError: An answer isn't an object, or its ``results`` don't match
            its batch's symbols one to one; its ``body`` is that answer and its ``status``
            ``None``.
        RequestFailedError: Any other request failure, a 400 with another body included,
            for the whole call.
    """
    if not symbols:
        return []
    entries: list[_T | UnknownSymbol] = []
    for start in range(0, len(symbols), batch):
        found = yield from _read_batch(
            state,
            url,
            symbols[start : start + batch],
            key=key,
            build=build,
            field=field,
            params=params,
        )
        entries.extend(found)
    return entries


def _read_batch(  # noqa: PLR0913 -- read_by_symbols' arguments, for one batch
    state: ClientState,
    url: str,
    symbols: list[str],
    *,
    key: Callable[[Mapping[str, Any]], str | None],
    build: Callable[[str, Mapping[str, Any]], _T],
    field: str,
    params: Mapping[str, str],
) -> Routine[list[_T | UnknownSymbol]]:
    try:
        answer = yield from request(
            state, "GET", url, params={"symbols": ",".join(symbols), **params}
        )
    except RequestRefusedError as error:
        if not _reports_inactive(error):
            raise
        return [UnknownSymbol(symbol) for symbol in symbols]
    results = answer.get("results") if isinstance(answer, dict) else None
    return assemble(
        symbols,
        results,
        key=key,
        build=build,
        missing=UnknownSymbol,
        url=url,
        body=answer,
        field=field,
    )


def _mismatch(url: str, body: object, reason: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(method="GET", url=url, body=body, detail=reason)


def record_symbol(item: Mapping[str, Any]) -> str | None:
    """Read a result item's ``symbol``: the ``key`` of a batched read answered by symbol."""
    value = item.get("symbol")
    return value if isinstance(value, str) else None


def _reports_inactive(error: RequestRefusedError) -> bool:
    body = error.body
    if error.status != _BAD_REQUEST or not isinstance(body, dict):
        return False
    report = cast("dict[str, object]", body)
    return list(report) == ["inactive_instruments"] and isinstance(
        report["inactive_instruments"], list
    )
