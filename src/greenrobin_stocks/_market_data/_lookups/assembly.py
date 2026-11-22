"""Batched assembly: a list answer matched to the values sent, one entry per value.

Also the batched symbol read, one ``?symbols=`` request whose answer is assembled so.
"""

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Any, TypeVar, cast

from greenrobin_stocks._core import ClientState, GreenrobinStocksError, Routine
from greenrobin_stocks._market_data._lookups.vocabulary import UnknownSymbol
from greenrobin_stocks._request import RequestRefusedError, UnexpectedResponseError, request

_T = TypeVar("_T")
_M = TypeVar("_M")

_BAD_REQUEST = 400
_NO_PARAMS: Mapping[str, str] = MappingProxyType({})


class MismatchError(GreenrobinStocksError):
    """``assemble``'s refusal of a list answer that doesn't match the values sent.

    ``assemble`` holds no URL, so each caller raises ``UnexpectedResponseError`` in its
    place, with the message as the reason; the message holds no value from the answer.
    """


def assemble(  # noqa: PLR0913 -- what to match, how to key, build and mark it, and the field
    sent: list[str],
    results: object,
    *,
    key: Callable[[Mapping[str, Any]], str | None],
    build: Callable[[Mapping[str, Any]], _T],
    missing: Callable[[str], _M],
    field: str = "symbol",
) -> list[_T | _M]:
    """Match ``results`` to the distinct values sent, by key, never by position.

    Args:
        sent: The distinct values sent, normalized: symbols upper-cased, ids lower-cased.
        results: The answer's ``results``, one item per value sent; a ``None`` item is
            Robinhood's report of a value it has no record for.
        key: Maps an item to the value it answers, or ``None`` when it names none.
        build: Turns a matched item into its record.
        missing: Makes the marker for a value no item matches.
        field: The item field ``key`` reads, named when an item doesn't match.

    Returns:
        One entry per value sent, in order: its record, or its marker.

    Raises:
        MismatchError: ``results`` isn't a list as long as ``sent``; or an item isn't an
            object, or its ``field`` names no value, a value not sent or one already matched.
    """
    if not isinstance(results, list):
        raise MismatchError("no results list")
    if len(cast("list[object]", results)) != len(sent):
        raise MismatchError("results don't match the values sent one to one")
    wanted = set(sent)
    matched: dict[str, Mapping[str, Any]] = {}
    for item in cast("list[object]", results):
        if item is None:
            continue
        if not isinstance(item, Mapping):
            raise MismatchError("a result isn't an object")
        record = cast("Mapping[str, Any]", item)
        value = key(record)
        if value is None or value not in wanted:
            raise MismatchError(f"a result's {field} matches no value sent")
        if value in matched:
            raise MismatchError(f"two results have the same {field}")
        matched[value] = record
    return [build(matched[value]) if value in matched else missing(value) for value in sent]


def read_by_symbols(  # noqa: PLR0913 -- the batched read, assemble's callbacks and field, params
    state: ClientState,
    url: str,
    symbols: list[str],
    *,
    key: Callable[[Mapping[str, Any]], str | None],
    build: Callable[[Mapping[str, Any]], _T],
    field: str = "symbol",
    params: Mapping[str, str] = _NO_PARAMS,
) -> Routine[list[_T | UnknownSymbol]]:
    """Read several symbols with one ``GET <url>?symbols=``, each answered in place.

    Robinhood answers a ``results`` list with a ``null`` item for a symbol it has no record
    of, or, when every symbol sent is inactive, a 400 whose body is exactly
    ``{"inactive_instruments": [...]}``; both are read as ``UnknownSymbol`` entries.

    Args:
        state: The client's state.
        url: The batched endpoint.
        symbols: The distinct symbols to send, normalized.
        key: Maps a result item to the symbol it answers, or ``None`` when it names none.
        build: Turns a matched item into its record.
        field: The item field ``key`` reads, named when an item doesn't match.
        params: Query entries sent beside ``symbols``.

    Returns:
        One entry per symbol, in order: its record, or ``UnknownSymbol``. ``[]`` with no
        request for no symbols.

    Raises:
        UnexpectedResponseError: The answer isn't an object, or its ``results`` don't match
            the symbols one to one; its ``body`` is the answer and its ``status`` ``None``.
        RequestFailedError: Any other request failure, a 400 with another body included.
    """
    if not symbols:
        return []
    try:
        answer = yield from request(
            state, "GET", url, params={"symbols": ",".join(symbols), **params}
        )
    except RequestRefusedError as error:
        if not _reports_inactive(error):
            raise
        return [UnknownSymbol(symbol) for symbol in symbols]
    results = answer.get("results") if isinstance(answer, dict) else None
    try:
        return assemble(symbols, results, key=key, build=build, missing=UnknownSymbol, field=field)
    except MismatchError as mismatch:
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail=str(mismatch)
        ) from None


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
