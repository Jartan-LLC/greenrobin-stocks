"""The drift check's report: each read's drift line, the closing count line and the exit.

``compare`` walks a read's answer for models and compares each model's ``.raw`` keys with the
payload keys its class declares, by payload path: received keys it doesn't declare, and
declared keys no model of that class at that path received. A nested model's path step is
the payload key its field is read from, as in Robinhood's answer. It reads keys and declared
field names only: a field's value is never converted, formatted or compared, and an
attribute is read only to test whether it is a model, a list or a tuple to walk. A mapping
is walked, by its values, only as the answer itself or inside a list or a tuple. Keys of a
mapping are never read, nor anything inside a key the model doesn't declare. An answer
holding no model is reported by the live suite's ``result_line``.

A drift line never fails a read: the outcome and the exit come from pytest's own status and
whether a read ran. Nothing here imports pytest or does I/O; ``drift_plugin`` wires it to a
run.
"""

import dataclasses
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import Final, cast

from greenrobin_stocks._models.base import Model, declared_fields
from greenrobin_stocks._models.model import declared_keys
from tests.integration.report import counted, result_line

NO_READ_EXIT: Final = 5
PASSED: Final = "passed"
SKIPPED: Final = "skipped"
FAILED: Final = "failed"


@dataclasses.dataclass(frozen=True)
class Comparison:
    """One answer's field drift, as sorted payload paths, each listed once.

    Attributes:
        not_declared: Received keys their model's class doesn't declare.
        not_received: Declared keys no model of that class at that path received.
    """

    not_declared: tuple[str, ...]
    not_received: tuple[str, ...]


_Seen = dict[tuple[str, type[Model]], list[Model]]


def _child(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _walkable(value: object) -> bool:
    return isinstance(value, Model | list | tuple)


def _walk(value: object, path: str, seen: _Seen) -> None:
    # Model first: a model is a dataclass too.
    if isinstance(value, Model):
        seen.setdefault((path, type(value)), []).append(value)
        cls = type(value)
        for name, key in zip(declared_fields(cls), declared_keys(cls), strict=True):
            attribute = getattr(value, name)
            if _walkable(attribute):
                _walk(attribute, _child(path, key), seen)
    elif isinstance(value, list | tuple):
        for item in cast("Sequence[object]", value):
            _walk(item, path, seen)
    elif isinstance(value, Mapping):
        for item in cast("Mapping[object, object]", value).values():
            _walk(item, path, seen)
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for field in dataclasses.fields(value):
            attribute = getattr(value, field.name)
            if _walkable(attribute):
                _walk(attribute, _child(path, field.name), seen)


def compare(value: object) -> Comparison | None:
    """Compare the models in a read's answer with the payload keys their classes declare.

    A key holding ``null`` or ``""`` is received. A key the model doesn't declare is listed
    by its path, whatever it holds, and nothing inside it is read; a declared nested field
    not received is listed by its own path, and its model's fields aren't.

    Args:
        value: What the read returned.

    Returns:
        The drift by payload path, or ``None`` when the answer holds no model.
    """
    seen: _Seen = {}
    _walk(value, "", seen)
    if not seen:
        return None
    not_declared: set[str] = set()
    not_received: set[str] = set()
    for (path, cls), models in seen.items():
        declared = declared_keys(cls)
        received = {key for model in models for key in model.raw}
        not_declared.update(_child(path, key) for key in received if key not in declared)
        not_received.update(_child(path, key) for key in declared if key not in received)
    return Comparison(tuple(sorted(not_declared)), tuple(sorted(not_received)))


@dataclasses.dataclass(frozen=True)
class DriftLine:
    """A read's line, and whether it lists a field.

    Attributes:
        text: The line, in names and counts only.
        lists_field: Whether it lists a field not declared or not received.
    """

    text: str
    lists_field: bool


def _paths(paths: tuple[str, ...]) -> str:
    return f"{len(paths)}: {', '.join(paths)}" if paths else "0"


def drift_line(method: str, value: object) -> DriftLine:
    """Report a passing read by its item count and its field drift.

    Args:
        method: The method the read called.
        value: What it returned.

    Returns:
        ``<method>: <n> items|entries; not declared <k>[: <paths>]; not received <m>[:
        <paths>]``, counting a mapping's entries, a list's or tuple's items, or one item for
        a model or a composite, the noun singular when ``<n>`` is 1; ``result_line``'s text
        when the answer holds no model.
    """
    comparison = compare(value)
    if comparison is None:
        return DriftLine(result_line(method, value), lists_field=False)
    if isinstance(value, Mapping):
        size = counted(len(cast("Mapping[object, object]", value)), "entry", "entries")
    elif isinstance(value, list | tuple):
        size = counted(len(cast("Sequence[object]", value)), "item", "items")
    else:
        size = counted(1, "item", "items")
    text = (
        f"{method}: {size}; not declared {_paths(comparison.not_declared)}; "
        f"not received {_paths(comparison.not_received)}"
    )
    return DriftLine(text, lists_field=bool(comparison.not_declared or comparison.not_received))


class Summariser:
    """The run's summariser: each passing read's drift line, recording reads that list a field.

    Attributes:
        listed: The methods whose line listed a field.
    """

    def __init__(self) -> None:
        """Start with no method listed."""
        self.listed: set[str] = set()

    def __call__(self, method: str, value: object) -> str:
        """Return the read's drift line, recording ``method`` when it lists a field."""
        line = drift_line(method, value)
        if line.lists_field:
            self.listed.add(method)
        return line.text


def final_outcome(previous: str | None, report_outcome: str, when: str) -> str | None:
    """Fold one phase's report into a read's outcome.

    Args:
        previous: The read's outcome so far, or ``None`` before any.
        report_outcome: The phase's outcome: ``passed``, ``skipped`` or ``failed``.
        when: The phase: ``setup``, ``call`` or ``teardown``.

    Returns:
        ``failed`` once any phase failed, else ``skipped`` once any phase skipped, else
        ``passed`` for a passing call; otherwise ``previous``.
    """
    if FAILED in (previous, report_outcome):
        return FAILED
    if SKIPPED in (previous, report_outcome):
        return SKIPPED
    if when == "call" and report_outcome == PASSED:
        return PASSED
    return previous


def closing_line(outcomes: Mapping[str, str], listed: Collection[str]) -> str:
    """Count the run's reads by outcome, and the passed reads whose line listed a field.

    Args:
        outcomes: Each read's method and final outcome.
        listed: The methods whose drift line listed a field.

    Returns:
        ``drift-check: <p> passed, <s> skipped, <f> failed; <d> with fields listed``.
    """
    counts = Counter(outcomes.values())
    with_fields = sum(
        1 for method, outcome in outcomes.items() if outcome == PASSED and method in listed
    )
    return (
        f"drift-check: {counts[PASSED]} passed, {counts[SKIPPED]} skipped, "
        f"{counts[FAILED]} failed; {with_fields} with fields listed"
    )


def run_exit(status: int, read_ran: bool) -> int:
    """Return the run's exit from pytest's status and whether a read ran.

    Args:
        status: pytest's exit status: a read failure's, a stop's or any error's when non-zero.
        read_ran: Whether any read of a registered case ran, skipped included.

    Returns:
        ``status`` when non-zero; else ``NO_READ_EXIT`` when no read ran, else 0.
    """
    if status != 0:
        return status
    return 0 if read_ran else NO_READ_EXIT
