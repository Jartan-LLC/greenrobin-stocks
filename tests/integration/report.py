"""The live suite's report terms: the one place a live line is worded.

A line names a method and holds only class names, counts, field names and an HTTP status.
None of these functions reads a message, a body, an argument, a mapping key or a field's
value for output: ``result_line`` reads a model's attributes only to test them against
``None``.
"""

from collections.abc import Iterable, Mapping, Sequence, Sized
from typing import Final, cast

from greenrobin_stocks._models.base import Model, declared_fields

NO_STATUS: Final = "no status"
NOTHING_TO_READ: Final = "nothing to read"


def failure_line(method: str, exc: BaseException) -> str:
    """Report a failure by the exception's class and the HTTP status it carries.

    Args:
        method: The method that failed, or ``login`` for the login.
        exc: What it raised.

    Returns:
        ``<method>: <class name> <status>``; the status is ``exc.status`` when that is an
        ``int`` (not a ``bool``), else ``no status``.
    """
    return f"{method}: {type(exc).__name__} {status_text(exc) or NO_STATUS}"


def status_text(exc: BaseException) -> str | None:
    """Give the HTTP status an error carries, as text.

    Args:
        exc: The error.

    Returns:
        ``exc.status`` when that is an ``int`` (not a ``bool``); ``None`` otherwise.
    """
    status = getattr(exc, "status", None)
    return str(status) if isinstance(status, int) and not isinstance(status, bool) else None


def skip_line(method: str, reason: str) -> str:
    """Report a skipped case.

    Args:
        method: The method whose case was skipped.
        reason: ``nothing to read``, or the class name of the exception that skipped it.

    Returns:
        ``<method>: skipped: <reason>``.
    """
    return f"{method}: skipped: {reason}"


def counted(count: int, one: str, many: str) -> str:
    """Give ``count`` with its noun: ``one`` when it is 1, ``many`` otherwise."""
    return f"{count} {one if count == 1 else many}"


def result_line(method: str, value: object) -> str:
    """Report what a passing case returned, by its shape.

    A model gives the fields it declares that hold a value; a list or tuple, its item count
    and the fields its model items hold; a mapping, its entry count and the fields of the
    models among its values and in its list or tuple values; anything else, its type name,
    and its size when it has one.

    Args:
        method: The method the case called.
        value: What the method returned.

    Returns:
        The line, in report terms only.
    """
    if isinstance(value, Model):
        return f"{method}: fields {', '.join(held_fields(value)) or 'none'}"
    if isinstance(value, list | tuple):
        items = cast("Sequence[object]", value)
        return f"{method}: {counted(len(items), 'item', 'items')}{_fields_of(_models(items))}"
    if isinstance(value, Mapping):
        entries = cast("Mapping[object, object]", value)
        fields = _fields_of(_mapping_models(entries.values()))
        return f"{method}: {counted(len(entries), 'entry', 'entries')}{fields}"
    size = f" of {len(value)}" if isinstance(value, Sized) else ""
    return f"{method}: {type(value).__name__}{size}"


def held_fields(model: Model) -> list[str]:
    """Name the fields ``model`` declares that hold a value, in declaration order."""
    return [name for name in declared_fields(type(model)) if getattr(model, name) is not None]


def _models(items: Iterable[object]) -> list[Model]:
    return [item for item in items if isinstance(item, Model)]


def _mapping_models(values: Iterable[object]) -> list[Model]:
    found: list[Model] = []
    for value in values:
        if isinstance(value, Model):
            found.append(value)
        elif isinstance(value, list | tuple):
            found.extend(_models(cast("Sequence[object]", value)))
    return found


def _fields_of(models: list[Model]) -> str:
    names = list(dict.fromkeys(name for model in models for name in held_fields(model)))
    return f"; fields {', '.join(names)}" if names else ""
