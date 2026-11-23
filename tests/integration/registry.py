"""The live suite's read cases and never-call entries, collected from one module per area.

Each module of the ``tests.integration.cases`` package declares ``CASES``, the read cases
the live run calls, and ``NEVER_CALL``, the public ``Client`` methods it never calls, each
with its kind. A case's call may return :class:`Noted` to have lines printed after its own.
:func:`collect` merges them into one :class:`Registry`, and :func:`uncovered` names the
public methods of a client class that are on neither list.
Error messages name methods and modules only, never a value.
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import TypeVar, cast

from greenrobin_stocks import Client

CASES_PACKAGE = "tests.integration.cases"

_T = TypeVar("_T")


class Kind(Enum):
    """Why the live suite never calls a method."""

    ORDER = "order"
    MONEY = "money"
    ACCOUNT_EDIT = "account edit"
    SESSION = "session"


@dataclass(frozen=True)
class NeverCall:
    """A public method the live suite never calls, and its kind."""

    method: str
    kind: Kind


@dataclass(frozen=True)
class CaseContext:
    """What a read case's call receives.

    Attributes:
        client: The logged-in client of the run.
        source_value: The value of the case's source case, or ``None`` when it has none.
        tmp_dir: A temporary directory for files the call saves, removed after the call.
    """

    client: Client
    source_value: object
    tmp_dir: Path


@dataclass(frozen=True)
class ReadCase:
    """One live call of a read method.

    Attributes:
        method: The ``Client`` method the case calls.
        call: Calls the method once and returns the value to report.
        source: Another case whose value this case takes as its input.
        skip_on: Exception classes that skip the case, reported by class name.
    """

    method: str
    call: Callable[[CaseContext], object]
    source: str | None = None
    skip_on: tuple[type[Exception], ...] = ()


@dataclass(frozen=True)
class Noted:
    """A case's value, with lines the run prints after the case's own line.

    Attributes:
        value: What the case read: the run's summariser reports it, and a case taking this
            case as its source gets it as its source value.
        lines: Lines in report terms, holding no value the case read.
    """

    value: object
    lines: tuple[str, ...]


class RegistryError(Exception):
    """The declared cases and never-call entries don't form a valid registry."""


class DuplicateMethodError(RegistryError):
    """A method is declared more than once, as a case or a never-call entry."""


@dataclass(frozen=True)
class Registry:
    """Every read case and never-call entry of a run, checked when built.

    Raises:
        DuplicateMethodError: A method is declared twice, as a case or an entry.
        RegistryError: A case's source names no case, or sources form a cycle.
    """

    cases: tuple[ReadCase, ...]
    never_call: tuple[NeverCall, ...]

    def __post_init__(self) -> None:
        """Check the declarations; see the class docstring."""
        seen: set[str] = set()
        for method in [c.method for c in self.cases] + [e.method for e in self.never_call]:
            if method in seen:
                raise DuplicateMethodError(f"{method} is declared more than once")
            seen.add(method)
        sources = {c.method: c.source for c in self.cases}
        for case in self.cases:
            if case.source is not None and case.source not in sources:
                raise RegistryError(f"{case.method}: its source {case.source} is not a case")
        for case in self.cases:
            chain = {case.method}
            source = case.source
            while source is not None:
                if source in chain:
                    # The repeated source is on the cycle; the case may only lead into it.
                    raise RegistryError(f"{source}: its sources form a cycle")
                chain.add(source)
                source = sources[source]

    def case(self, method: str) -> ReadCase:
        """Return the read case of ``method``.

        Raises:
            KeyError: ``method`` has no read case.
        """
        for case in self.cases:
            if case.method == method:
                return case
        raise KeyError(method)


def collect(package: str = CASES_PACKAGE) -> Registry:
    """Build the registry from every module of ``package``, in module name order.

    Raises:
        RegistryError: A module doesn't declare ``CASES`` as a tuple of :class:`ReadCase`, or
            ``NEVER_CALL`` as a tuple of :class:`NeverCall`; the message names it.
        DuplicateMethodError: A method is declared twice across the modules.
    """
    cases: list[ReadCase] = []
    never_call: list[NeverCall] = []
    root = importlib.import_module(package)
    for name in sorted(info.name for info in pkgutil.iter_modules(root.__path__)):
        module = importlib.import_module(f"{package}.{name}")
        cases.extend(_declared(module, "CASES", ReadCase))
        never_call.extend(_declared(module, "NEVER_CALL", NeverCall))
    return Registry(tuple(cases), tuple(never_call))


def _declared(module: ModuleType, name: str, kind: type[_T]) -> tuple[_T, ...]:
    value: object = getattr(module, name, None)
    items = cast("tuple[object, ...]", value) if isinstance(value, tuple) else None
    if items is None or not all(isinstance(item, kind) for item in items):
        raise RegistryError(f"{module.__name__} declares no {name} tuple of {kind.__name__}")
    return cast("tuple[_T, ...]", items)


def uncovered(client_cls: type[object], registry: Registry) -> list[str]:
    """Return, sorted, the public methods of ``client_cls`` with no case and no entry."""
    covered = {c.method for c in registry.cases} | {e.method for e in registry.never_call}
    return sorted(
        name
        for name in dir(client_cls)
        if not name.startswith("_") and callable(getattr(client_cls, name)) and name not in covered
    )
