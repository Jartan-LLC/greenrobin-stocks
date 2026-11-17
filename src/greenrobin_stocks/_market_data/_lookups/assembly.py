"""Batched assembly: a list answer matched to the values sent, one entry per value."""

from collections.abc import Callable, Mapping
from typing import Any, TypeVar, cast

from greenrobin_stocks._market_data._lookups.vocabulary import IncompleteResponseError

_T = TypeVar("_T")
_M = TypeVar("_M")


def assemble(  # noqa: PLR0913 -- the CONTRACT's parameters, plus the error's field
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
        IncompleteResponseError: ``results`` isn't a list as long as ``sent`` (field
            ``results``); or an item isn't an object, names no value, a value not sent or
            one already matched (``field``).
    """
    if not isinstance(results, list) or len(cast("list[object]", results)) != len(sent):
        raise IncompleteResponseError("results")
    wanted = set(sent)
    matched: dict[str, Mapping[str, Any]] = {}
    for item in cast("list[object]", results):
        if item is None:
            continue
        if not isinstance(item, Mapping):
            raise IncompleteResponseError(field)
        record = cast("Mapping[str, Any]", item)
        value = key(record)
        if value is None or value not in wanted or value in matched:
            raise IncompleteResponseError(field)
        matched[value] = record
    return [build(matched[value]) if value in matched else missing(value) for value in sent]
