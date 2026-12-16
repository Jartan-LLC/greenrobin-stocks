"""The surface records the signature check compares, and their JSON form across the child.

The fields and values are those of the API diff report's reader (``tests/api_diff/surface.py``),
which the surface child converts field by field: the rule never imports the package, and the
reader module does at import time. Client methods carry the reader's coroutine flag;
constructors carry none.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Literal, TypeVar, cast, get_args

ExportKind = Literal["client", "model", "exception", "type"]
ParameterKind = Literal[
    "positional-only", "positional-or-keyword", "var-positional", "keyword-only", "var-keyword"
]
_Kind = TypeVar("_Kind", ExportKind, ParameterKind)
_EXPORT_KINDS = cast("tuple[ExportKind, ...]", get_args(ExportKind))
# The exports whose constructors the child reads and the rule compares, whatever their kind:
# callers build these for test doubles. Every other exported constructor is private (N-7).
CALLER_BUILT: tuple[str, ...] = ("UnknownSymbol", "NoPrice", "UnknownContract")
_PARAMETER_KINDS = cast("tuple[ParameterKind, ...]", get_args(ParameterKind))

# A problem that concerns only an annotation hides nothing the rule compares, so it doesn't
# make the surface unreadable. Any other wording blocks, so a change in the reader's wording
# fails safe.
_IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
_ANNOTATION_ONLY = re.compile(
    rf"{_IDENTIFIER}\.{_IDENTIFIER}: (?:parameter {_IDENTIFIER}|return): "
    r"annotation has no stable text: .+"
)


@dataclass(frozen=True)
class Param:
    """One parameter a caller passes; ``None`` means the default or annotation is absent."""

    name: str
    kind: ParameterKind
    default: str | None
    annotation: str | None


@dataclass(frozen=True)
class Signature:
    """A client method or an exported class's constructor, its receiver left out.

    ``owner`` is ``Client``, ``AsyncClient`` or the export's name; a constructor's ``name``
    is ``__init__``.
    """

    owner: str
    name: str
    parameters: tuple[Param, ...]
    returns: str | None

    @property
    def label(self) -> str:
        """``owner.name``, as the reader's problems name the callable."""
        return f"{self.owner}.{self.name}"


@dataclass(frozen=True)
class ClientMethod(Signature):
    """A ``Client`` or ``AsyncClient`` method, and whether it is a coroutine function."""

    coroutine: bool


@dataclass(frozen=True)
class Export:
    """One name in ``greenrobin_stocks.__all__`` and its kind."""

    name: str
    kind: ExportKind


@dataclass(frozen=True)
class Surface:
    """One package's declared version, exports, client methods, constructors and problems."""

    version: str
    exports: tuple[Export, ...]
    methods: tuple[ClientMethod, ...]
    constructors: tuple[Signature, ...]
    problems: tuple[str, ...]


def surface_to_json(surface: Surface) -> str:
    """The surface as one JSON object, ASCII only."""
    return json.dumps(asdict(surface))


def surface_from_json(text: str) -> Surface:
    """Read the JSON object :func:`surface_to_json` writes.

    Raises:
        ValueError: The text isn't JSON, or names the first field missing or malformed.
    """
    try:
        data: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"not JSON: {error}") from error
    top = _object(data, "surface")
    return Surface(
        version=_text(top, "version", "version"),
        exports=tuple(
            Export(_text(item, "name", where), _choice(item, "kind", where, _EXPORT_KINDS))
            for item, where in _objects(top, "exports")
        ),
        methods=tuple(_method(item, where) for item, where in _objects(top, "methods")),
        constructors=tuple(
            _signature(item, where) for item, where in _objects(top, "constructors")
        ),
        problems=tuple(
            _string(value, f"problems[{index}]")
            for index, value in enumerate(_list(top, "problems", "problems"))
        ),
    )


def blocking_problems(problems: Iterable[str]) -> tuple[str, ...]:
    """The problems that make a surface unreadable: all but those about an annotation alone."""
    return tuple(problem for problem in problems if not _ANNOTATION_ONLY.fullmatch(problem))


def _signature(item: dict[str, object], where: str) -> Signature:
    parameters = tuple(
        Param(
            _text(param, "name", at),
            _choice(param, "kind", at, _PARAMETER_KINDS),
            _optional_text(param, "default", at),
            _optional_text(param, "annotation", at),
        )
        for param, at in _objects(item, "parameters", where)
    )
    return Signature(
        _text(item, "owner", where),
        _text(item, "name", where),
        parameters,
        _optional_text(item, "returns", where),
    )


def _method(item: dict[str, object], where: str) -> ClientMethod:
    signature = _signature(item, where)
    return ClientMethod(
        signature.owner,
        signature.name,
        signature.parameters,
        signature.returns,
        _boolean(item, "coroutine", where),
    )


def _object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {type(value).__name__}")
    return cast("dict[str, object]", value)


def _list(item: dict[str, object], key: str, where: str) -> list[object]:
    value = _field(item, key, where)
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a list, got {type(value).__name__}")
    return cast("list[object]", value)


def _objects(
    item: dict[str, object], key: str, parent: str = ""
) -> list[tuple[dict[str, object], str]]:
    where = f"{parent}.{key}" if parent else key
    return [
        (_object(value, f"{where}[{index}]"), f"{where}[{index}]")
        for index, value in enumerate(_list(item, key, where))
    ]


def _field(item: dict[str, object], key: str, where: str) -> object:
    if key not in item:
        raise ValueError(f"{where}: missing")
    return item[key]


def _string(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a string, got {type(value).__name__}")
    return value


def _text(item: dict[str, object], key: str, parent: str) -> str:
    where = key if parent == key else f"{parent}.{key}"
    return _string(_field(item, key, where), where)


def _boolean(item: dict[str, object], key: str, parent: str) -> bool:
    where = f"{parent}.{key}"
    value = _field(item, key, where)
    if not isinstance(value, bool):
        raise ValueError(f"{where}: expected a boolean, got {type(value).__name__}")
    return value


def _optional_text(item: dict[str, object], key: str, parent: str) -> str | None:
    where = f"{parent}.{key}"
    value = _field(item, key, where)
    return None if value is None else _string(value, where)


def _choice(item: dict[str, object], key: str, parent: str, allowed: tuple[_Kind, ...]) -> _Kind:
    where = f"{parent}.{key}"
    value = _string(_field(item, key, where), where)
    for choice in allowed:
        if value == choice:
            return choice
    raise ValueError(f"{where}: expected one of {', '.join(allowed)}, got {value!r}")
