"""Batched assembly: a list answer matched to the values sent, one entry per value.

Also the batched symbol read: ``?symbols=`` requests of at most the size its endpoint gives,
each answer assembled so.
"""

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._shared.vocabulary import UnknownSymbol
from greenrobin_stocks._request import RequestRefusedError, UnexpectedResponseError, request

_T = TypeVar("_T")
_M = TypeVar("_M")

_BAD_REQUEST = 400


@dataclass(frozen=True)
class Matching(Generic[_T, _M]):
    """How a batched answer's items match the values sent, and what each value becomes.

    An item's key is read from ``field`` only, so the field the errors name is the one
    matched.

    Attributes:
        field: The item field naming the value an item answers.
        read: Reads that field's value as the value it names, or ``None`` when it names none.
        build: Turns a value sent and the item matched to it into its record.
        missing: Makes the marker for a value no item matches.
        omitted_is_missing: Whether an answer may leave a value out, as it may answer it
            ``null``: fewer items than values sent are then read with ``missing`` for each
            value no item names, and a batched read refuses an answer with a ``next`` link,
            which may have been cut short. Otherwise the items match the values one to one.
    """

    field: str
    read: Callable[[object], str | None]
    build: Callable[[str, Mapping[str, Any]], _T]
    missing: Callable[[str], _M]
    omitted_is_missing: bool = False

    def key(self, item: Mapping[str, Any]) -> str | None:
        """Return the value ``item`` answers, read from its ``field``; ``None`` if it names none.

        Args:
            item: A result item.

        Returns:
            The value the item names, or ``None``.
        """
        return self.read(item.get(self.field))


@dataclass(frozen=True)
class SymbolsEndpoint:
    """Where a batched symbol read goes, and how many symbols one request carries.

    Attributes:
        url: The batched endpoint.
        batch: The most symbols one request carries.
        params: Query entries sent beside ``symbols``, with every batch.
    """

    url: str
    batch: int
    params: Mapping[str, str] = dataclasses.field(default_factory=dict[str, str])


def assemble(
    sent: list[str],
    results: object,
    matching: Matching[_T, _M],
    *,
    url: str,
    body: object,
) -> list[_T | _M]:
    """Match ``results`` to the distinct values sent, by key, never by position.

    Args:
        sent: The distinct values sent, normalized: symbols upper-cased, ids lower-cased.
        results: The answer's ``results``, one item per value sent; a ``None`` item is
            Robinhood's report of a value it has no record for, as is a value no item
            names when ``matching.omitted_is_missing`` is set.
        matching: The field each item is keyed by, its reader, the record builder and the
            marker for a value no item matches.
        url: The URL ``results`` was read from with a GET, for the error.
        body: What the error's ``body`` holds: the answer, or the records read from it.

    Returns:
        One entry per value sent, in order: its record, or its marker.

    Raises:
        UnexpectedResponseError: ``results`` isn't a list as long as ``sent`` (or, with
            ``matching.omitted_is_missing``, a list no longer than ``sent``); or an item
            isn't an object, or its ``matching.field`` names no value, a value not sent or
            one already matched. Its ``body`` is ``body`` and its ``status`` ``None``; its
            message holds no value from the answer.
    """
    if not isinstance(results, list):
        raise _mismatch(url, body, "the answer has no results list")
    count = len(cast("list[object]", results))
    if count > len(sent) or (count < len(sent) and not matching.omitted_is_missing):
        raise _mismatch(url, body, "the results don't match the values sent one to one")
    wanted = set(sent)
    matched: dict[str, Mapping[str, Any]] = {}
    for item in cast("list[object]", results):
        if item is None:
            continue
        if not isinstance(item, Mapping):
            raise _mismatch(url, body, "a result isn't an object")
        record = cast("Mapping[str, Any]", item)
        value = matching.key(record)
        if value is None or value not in wanted:
            raise _mismatch(url, body, f"a result's {matching.field} matches no value sent")
        if value in matched:
            raise _mismatch(url, body, f"two results have the same {matching.field}")
        matched[value] = record
    return [
        matching.build(value, matched[value]) if value in matched else matching.missing(value)
        for value in sent
    ]


def read_by_symbols(
    state: ClientState,
    endpoint: SymbolsEndpoint,
    symbols: list[str],
    matching: Matching[_T, UnknownSymbol],
) -> Routine[list[_T | UnknownSymbol]]:
    """Read several symbols with ``GET <url>?symbols=``, at most the endpoint's batch per request.

    The batches go out one after another, in the order of ``symbols``, and none follows a
    batch that fails. Each answer is matched to its own batch's symbols by ``matching``,
    never by position. Robinhood answers a ``results`` list with a ``null`` item for a symbol
    it has no record of, or, when every symbol of a request is inactive, a 400 whose body is
    exactly ``{"inactive_instruments": [...]}``; both are read as ``UnknownSymbol`` entries,
    as is a symbol the answer leaves out when ``matching.omitted_is_missing`` is set.

    Args:
        state: The client's state.
        endpoint: The batched endpoint, its batch size and the params sent with every batch.
        symbols: The distinct symbols to send, normalized.
        matching: How each answer's items are keyed and built.

    Returns:
        One entry per symbol, in order: its record, or ``UnknownSymbol``. ``[]`` with no
        request for no symbols.

    Raises:
        UnexpectedResponseError: An answer isn't an object, or its ``results`` don't match
            its batch's symbols one to one (with ``matching.omitted_is_missing``: has a
            ``next`` link, or holds more items than its batch's symbols); its ``body`` is that
            answer and its ``status`` ``None``.
        RequestFailedError: Any other request failure, a 400 with another body included,
            for the whole call.
    """
    if not symbols:
        return []
    entries: list[_T | UnknownSymbol] = []
    for start in range(0, len(symbols), endpoint.batch):
        found = yield from _read_batch(
            state, endpoint, symbols[start : start + endpoint.batch], matching
        )
        entries.extend(found)
    return entries


def _read_batch(
    state: ClientState,
    endpoint: SymbolsEndpoint,
    symbols: list[str],
    matching: Matching[_T, UnknownSymbol],
) -> Routine[list[_T | UnknownSymbol]]:
    try:
        answer = yield from request(
            state, "GET", endpoint.url, params={"symbols": ",".join(symbols), **endpoint.params}
        )
    except RequestRefusedError as error:
        if not _reports_inactive(error):
            raise
        return [UnknownSymbol(symbol) for symbol in symbols]
    if matching.omitted_is_missing and isinstance(answer, dict) and answer.get("next") is not None:
        # A paged answer may stop short of a symbol, which would then read as unknown.
        raise _mismatch(
            endpoint.url, answer, "the answer has a next link, so it may leave out a symbol sent"
        )
    results = answer.get("results") if isinstance(answer, dict) else None
    return assemble(symbols, results, matching, url=endpoint.url, body=answer)


def _mismatch(url: str, body: object, reason: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(method="GET", url=url, body=body, detail=reason)


def record_symbol(value: object) -> str | None:
    """Read a symbol field's value: the ``Matching.read`` of a batched read answered by symbol.

    Args:
        value: The item's value for the field.

    Returns:
        The value when it is a ``str``, else ``None``.
    """
    return value if isinstance(value, str) else None


def _reports_inactive(error: RequestRefusedError) -> bool:
    body = error.body
    if error.status != _BAD_REQUEST or not isinstance(body, dict):
        return False
    report = cast("dict[str, object]", body)
    return list(report) == ["inactive_instruments"] and isinstance(
        report["inactive_instruments"], list
    )
