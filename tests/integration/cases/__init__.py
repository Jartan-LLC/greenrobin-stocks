"""The live suite's read cases, one module per library area.

Each module declares module-level ``CASES: tuple[ReadCase, ...]``, the read cases of its
area, and ``NEVER_CALL: tuple[NeverCall, ...]``, the area's public methods the suite never
calls, both from ``tests.integration.registry``, whose ``collect`` reads every module here. A
module is named for its area, and ``client`` holds the core's methods.
"""

import datetime
from typing import TypeVar, cast

_T = TypeVar("_T")


def given(value: _T | None) -> _T:
    """Pass on a field a source case read, refusing one the source left absent.

    A ``None`` is refused rather than passed on: a method whose parameter is optional reads
    it as "no filter" and sends a wider read than the case asks for.

    Args:
        value: The field, possibly ``None``.

    Returns:
        ``value`` unchanged.

    Raises:
        TypeError: ``value`` is ``None``.
    """
    if value is None:
        raise TypeError("the source holds no value for a field this case passes")
    return value


def first(value: object, model: type[_T]) -> _T:
    """Return a source's first item, or the source itself when it is a single item.

    Args:
        value: The source case's value: a list, or one item for a source that returns one.
        model: The type the item must be.

    Returns:
        The first item of a non-empty list, or ``value`` itself.

    Raises:
        TypeError: The list is empty, or the item isn't a ``model``.
    """
    if isinstance(value, list):
        items = cast("list[object]", value)
        if not items:
            raise TypeError(f"the source holds no {model.__name__}")
        value = items[0]
    if not isinstance(value, model):
        raise TypeError(f"the source holds no {model.__name__}")
    return value


def local_today() -> datetime.date:
    """Return the local date, as ``date.today()`` gives it, from a timezone-aware clock reading."""
    return datetime.datetime.now(datetime.UTC).astimezone().date()
