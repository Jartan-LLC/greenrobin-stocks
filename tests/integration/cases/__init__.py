"""The live suite's read cases, one module per library area.

Each module declares module-level ``CASES: tuple[ReadCase, ...]``, the read cases of its
area, and ``NEVER_CALL: tuple[NeverCall, ...]``, the area's public methods the suite never
calls, both from ``tests.integration.registry``. A module is named for its area:
``sessions``, ``market_data``, ``accounts``, ``banking``, ``options``, ``stock_orders``,
``option_orders``, ``crypto``, ``documents``, and ``client`` for the core's methods.
"""

from typing import TypeVar, cast

_T = TypeVar("_T")


def given(value: _T | None) -> _T:
    """Pass on a field a source case read, for a method that requires it.

    Args:
        value: The field, possibly ``None``.

    Returns:
        ``value`` unchanged: a ``None`` still reaches the method, whose own argument check
        then fails the case.
    """
    return cast("_T", value)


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
