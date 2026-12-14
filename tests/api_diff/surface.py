"""The package's public surface as plain records, each record's report line, and the report's check.

:func:`read_surface` reads the imported ``greenrobin_stocks``: its exports with their kinds,
and every public method of ``Client`` and ``AsyncClient`` with its parameters, return
annotation and coroutine flag, as text. :func:`render` turns one record into its line in
``tests/api_diff/report.md``. :func:`compare_report` reads the report by its grammar and
compares it with a surface, and :func:`check_report` fails on every discrepancy at once.
The reader's problems and the report's findings go into one findings record, which keeps
the order the check reports them in.

Text is built from resolved objects by fixed rules, never from ``str(inspect.signature())``,
whose output names private module paths and differs between interpreters. A package class
reads as its exported name, any other class by a public module path checked to resolve to
it. A value the rules can't write reads as ``<no stable text>`` and adds one problem naming
the method, so the check fails on it rather than guessing.

Only :func:`read_report` opens a file, and nothing is sent: the surface comes from the
imported package.
"""

import decimal
import enum
import importlib
import inspect
import re
import types
import typing
from collections.abc import Callable, Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._models.model import Model
from tests.client.surface import Owned, handed_over, package_owned

ExportKind = Literal["client", "model", "exception", "type"]
ParameterKind = Literal[
    "positional-only", "positional-or-keyword", "var-positional", "keyword-only", "var-keyword"
]

PLACEHOLDER = "<no stable text>"

_KINDS: dict[inspect._ParameterKind, ParameterKind] = {
    inspect.Parameter.POSITIONAL_ONLY: "positional-only",
    inspect.Parameter.POSITIONAL_OR_KEYWORD: "positional-or-keyword",
    inspect.Parameter.VAR_POSITIONAL: "var-positional",
    inspect.Parameter.KEYWORD_ONLY: "keyword-only",
    inspect.Parameter.VAR_KEYWORD: "var-keyword",
}
_SCALARS: tuple[type, ...] = (types.NoneType, bool, int, float, str, bytes, decimal.Decimal)


@dataclass(frozen=True)
class Export:
    """One name in ``greenrobin_stocks.__all__`` and its kind."""

    name: str
    kind: ExportKind


@dataclass(frozen=True)
class Parameter:
    """One parameter a caller passes; ``None`` means the default or annotation is absent."""

    name: str
    kind: ParameterKind
    default: str | None
    annotation: str | None


@dataclass(frozen=True)
class Method:
    """One public method of ``Client`` or ``AsyncClient``, its receiver left out."""

    client: str
    name: str
    parameters: tuple[Parameter, ...]
    returns: str | None
    coroutine: bool


@dataclass(frozen=True)
class Surface:
    """The exports, both clients' methods and every value that has no stable text."""

    exports: tuple[Export, ...]
    methods: tuple[Method, ...]
    problems: tuple[str, ...]


_Stage = Literal["structure", "line", "fate", "export", "method", "reader"]
_STAGES: tuple[_Stage, ...] = typing.get_args(_Stage)


class _Findings:
    """Every finding of one reading, in the order the check reports them.

    A finding sorts by its stage, in ``_STAGES`` order, then by its report line where it
    has one; findings that tie keep the order they were added in.
    """

    def __init__(self) -> None:
        self._entries: list[tuple[int, int, str]] = []

    def add(self, stage: _Stage, text: str, *, line: int = 0) -> None:
        self._entries.append((_STAGES.index(stage), line, text))

    def texts(self) -> tuple[str, ...]:
        return tuple(text for _, _, text in sorted(self._entries, key=lambda e: e[:2]))


class _NoStableText(Exception):  # noqa: N818 - internal signal, never raised to a caller
    """A value the rules can't write; its message says why."""


def export_kind(
    obj: object,
    *,
    clients: tuple[type, ...] = (Client, AsyncClient),
    model_base: type = Model,
) -> ExportKind:
    """The kind of an exported object: client, then model, then exception, else type."""
    if any(obj is client for client in clients):
        return "client"
    if isinstance(obj, type) and issubclass(obj, model_base):
        return "model"
    if isinstance(obj, type) and issubclass(obj, BaseException):
        return "exception"
    return "type"


def read_surface() -> Surface:
    """The imported package's surface: exports in ``__all__`` order, then each client's methods."""
    exports: list[Export] = []
    # A class exported under several names renders by the first one ``__all__`` lists.
    exported: dict[type, str] = {}
    for name in greenrobin_stocks.__all__:
        obj = getattr(greenrobin_stocks, name)
        exports.append(Export(name, export_kind(obj)))
        if isinstance(obj, type):
            exported.setdefault(obj, name)
    findings = _Findings()
    methods = tuple(
        method
        for client, cls in (("Client", Client), ("AsyncClient", AsyncClient))
        for method in _collect_methods(cls, client, package_owned, exported, findings)
    )
    return Surface(tuple(exports), methods, findings.texts())


def read_methods(
    cls: type, *, client: str, owned: Owned, exported: Mapping[type, str]
) -> tuple[tuple[Method, ...], tuple[str, ...]]:
    """The public methods of ``cls``, in ``handed_over`` order, and their problems.

    Args:
        cls: The class whose methods are read.
        client: The name the records and problems give the class.
        owned: Which classes are the package's: they decide the methods handed over and
            which classes read by their exported name.
        exported: Each exported package class and its name in ``__all__``.

    Returns:
        The method records, and one problem per value that has no stable text.
    """
    findings = _Findings()
    methods = _collect_methods(cls, client, owned, exported, findings)
    return methods, findings.texts()


def _collect_methods(
    cls: type, client: str, owned: Owned, exported: Mapping[type, str], findings: _Findings
) -> tuple[Method, ...]:
    text = _Text(owned, exported)
    return tuple(
        _read_method(cls, name, client, text, findings) for name in handed_over(cls, owned=owned)
    )


def _read_method(cls: type, name: str, client: str, text: "_Text", found: _Findings) -> Method:
    label = f"{client}.{name}"
    attribute = getattr(cls, name)
    coroutine = inspect.iscoroutinefunction(attribute)
    try:
        signature = inspect.signature(attribute, eval_str=True)
    except Exception as exc:
        found.add("reader", f"{label}: annotations do not resolve: {type(exc).__name__}: {exc}")
        return Method(client, name, (), None, coroutine)
    listed = list(signature.parameters.values())
    if not isinstance(inspect.getattr_static(cls, name), staticmethod | classmethod):
        listed = listed[1:]
    parameters = tuple(
        Parameter(
            parameter.name,
            _KINDS[parameter.kind],
            _optional(
                parameter.default,
                text.default,
                found,
                f"{label}: parameter {parameter.name}: default",
            ),
            _optional(
                parameter.annotation,
                text.annotation,
                found,
                f"{label}: parameter {parameter.name}: annotation",
            ),
        )
        for parameter in listed
    )
    returns = _optional(
        signature.return_annotation, text.annotation, found, f"{label}: return: annotation"
    )
    method = Method(client, name, parameters, returns, coroutine)
    line = render(method)
    if not (line.startswith("- `") and line.endswith("`")):
        found.add("reader", f"{label}: the rendered line does not read - `...`: {line}")
    elif "`" in line[len("- `") : -1]:
        found.add("reader", f"{label}: the rendered line holds a backtick")
    return method


def _optional(
    value: object, write: Callable[[object], str], found: _Findings, what: str
) -> str | None:
    if value is inspect.Parameter.empty:
        return None
    try:
        return write(value)
    except _NoStableText as exc:
        found.add("reader", f"{what} has no stable text: {exc}")
        return PLACEHOLDER


class _Text:
    """The rules that write an annotation or a default as text."""

    def __init__(self, owned: Owned, exported: Mapping[type, str]) -> None:
        self._owned = owned
        self._exported = exported

    def annotation(self, value: object) -> str:
        if value is None or value is types.NoneType:
            return "None"
        origin = typing.get_origin(value)
        args = typing.get_args(value)
        if origin is Literal:
            return f"Literal[{', '.join(repr(arg) for arg in args)}]"
        if origin is typing.Unpack:
            return f"Unpack[{self.annotation(args[0])}]"
        if origin is typing.Union or origin is types.UnionType:
            return " | ".join(self.annotation(arg) for arg in args)
        if origin is typing.Annotated:
            # Before Python 3.13 typing.Annotated is a class, which the generic-class rule
            # below would take, and its repr isn't the form's name.
            msg = "form typing.Annotated is not listed"
            raise _NoStableText(msg)
        if isinstance(origin, type):
            return f"{self._cls(origin)}[{', '.join(self._argument(arg) for arg in args)}]"
        if origin is not None:
            msg = f"form {origin!r} is not listed"
            raise _NoStableText(msg)
        if isinstance(value, type):
            return self._cls(value)
        if isinstance(value, str | typing.ForwardRef):
            spelled = value if isinstance(value, str) else value.__forward_arg__
            msg = f"string annotation {spelled!r} does not resolve"
            raise _NoStableText(msg)
        msg = f"form {type(value).__name__} is not listed"
        raise _NoStableText(msg)

    def _argument(self, value: object) -> str:
        if value is Ellipsis:
            return "..."
        if isinstance(value, list):
            items = typing.cast("list[object]", value)
            return f"[{', '.join(self.annotation(item) for item in items)}]"
        return self.annotation(value)

    def _cls(self, value: type) -> str:
        """A class: builtin by name, package class by exported name, else by public path."""
        if value.__module__ == "builtins":
            return value.__name__
        if self._owned(value):
            if value not in self._exported:
                msg = f"class {value.__module__}.{value.__qualname__} is not exported"
                raise _NoStableText(msg)
            return self._exported[value]
        public = ".".join(part for part in value.__module__.split(".") if not part.startswith("_"))
        if not public or _resolve(public, value.__qualname__) is not value:
            msg = f"no public path resolves to {value.__module__}.{value.__qualname__}"
            raise _NoStableText(msg)
        return f"{public}.{value.__qualname__}"

    def default(self, value: object) -> str:
        if isinstance(value, enum.Enum):
            return f"{self._cls(type(value))}.{value.name}"
        if type(value) in _SCALARS:
            return repr(value)
        if type(value) is tuple:
            items = typing.cast("tuple[object, ...]", value)
            texts = [self._item(item) for item in items]
            return f"({texts[0]},)" if len(texts) == 1 else f"({', '.join(texts)})"
        definer = next(klass for klass in type(value).__mro__ if "__repr__" in vars(klass))
        if self._owned(type(value)) and self._owned(definer):
            return repr(value)
        msg = f"value of type {type(value).__name__} is not listed"
        raise _NoStableText(msg)

    def _item(self, value: object) -> str:
        if isinstance(value, enum.Enum) or type(value) in _SCALARS:
            return self.default(value)
        msg = f"value of type {type(value).__name__} is not listed"
        raise _NoStableText(msg)


def _resolve(module: str, qualname: str) -> object:
    try:
        found: object = importlib.import_module(module)
    except ImportError:
        return None
    for part in qualname.split("."):
        found = getattr(found, part, None)
    return found


def render(entry: Export | Method) -> str:
    """The entry's whole line in the report.

    An export reads ``- `Name`: kind``; a method as a ``def`` writes its signature, with
    ``async`` before a coroutine's client name.
    """
    if isinstance(entry, Export):
        return f"- `{entry.name}`: {entry.kind}"
    returns = "" if entry.returns is None else f" -> {entry.returns}"
    mark = "async " if entry.coroutine else ""
    return f"- `{mark}{entry.client}.{entry.name}({_parameters(entry.parameters)}){returns}`"


def _parameters(parameters: tuple[Parameter, ...]) -> str:
    written: list[str] = []
    variadic = any(p.kind == "var-positional" for p in parameters)
    for index, parameter in enumerate(parameters):
        if parameter.kind == "keyword-only" and not variadic and "*" not in written:
            written.append("*")
        written.append(_parameter(parameter))
        following = parameters[index + 1] if index + 1 < len(parameters) else None
        if parameter.kind == "positional-only" and (
            following is None or following.kind != "positional-only"
        ):
            written.append("/")
    return ", ".join(written)


def _parameter(parameter: Parameter) -> str:
    stars = {"var-positional": "*", "var-keyword": "**"}.get(parameter.kind, "")
    text = f"{stars}{parameter.name}"
    if parameter.annotation is not None:
        text += f": {parameter.annotation}"
        if parameter.default is not None:
            text += f" = {parameter.default}"
    elif parameter.default is not None:
        text += f"={parameter.default}"
    return text


# The report's grammar and its comparison with a surface

TITLE = "# API changes from 3.4.16 to 4.0.0"
NAMES = "## 3.4.16 names"
EXPORTS = "## 4.0.0 exports"
CLIENTS = ("Client", "AsyncClient")
HEADINGS = (NAMES, EXPORTS, *(f"## {client}" for client in CLIENTS))
TABLE_HEADER = "| 3.4.16 name | Fate | 4.0.0 method | Reason | Issue or decision |"
TABLE_SEPARATOR = "| --- | --- | --- | --- | --- |"
FAILURE_HEADER = "tests/api_diff/report.md differs from the package:"

_HEADING = re.compile(r"^#{1,2}\s")
_CODE_SPAN = re.compile(r"`[^`]*`")
_REFERENCE_DEFINITION = re.compile(r"^\s*\[[^\]]+\]:")
_LINK_MARKS = ("](", "<http", "http://", "https://")
_ROW_NAME = re.compile(r"^`([A-Za-z_]\w*)`$")
_ROW_METHODS = re.compile(r"^`\w+`(, `\w+`)*$")
_EXPORT = re.compile(r"^- `([A-Za-z_]\w*)`: (client|model|exception|type)$")
_METHOD = re.compile(r"^- `(async )?(Client|AsyncClient)\.(\w+)\([^`]*`$")


def read_report(path: Path) -> str:
    """The report's text; a missing file fails, it never skips."""
    if not path.is_file():
        msg = f"add, file {path}: missing"
        raise AssertionError(msg)
    return path.read_text(encoding="utf-8")


@dataclass(frozen=True)
class _Row:
    name: str
    fate: str
    methods: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class _Listed:
    """An export or method entry: its key, its value (kind or whole line) and line."""

    key: str
    value: str
    line: int


@dataclass
class _Parsed:
    heading_lines: dict[str, int]
    table_lines: int
    rows: list[_Row]
    exports: list[_Listed]
    methods: dict[str, list[_Listed]]


def _parse_row(line: str) -> tuple[str, str, tuple[str, ...]] | None:
    stripped = line.strip()
    closed = stripped.endswith("|") and len(stripped) >= 2
    cells = [cell.strip() for cell in stripped[1:-1].split("|")] if closed else []
    if len(cells) != 5:
        return None
    name_cell, fate, methods, reason, issue = cells
    name = _ROW_NAME.match(name_cell)
    well_formed = {
        "kept": not methods,
        "renamed": bool(_ROW_METHODS.match(methods) and reason and issue),
        "removed": not methods and bool(reason and issue),
    }
    if name is None or not well_formed.get(fate, False):
        return None
    renamed_to = tuple(method.strip("`") for method in methods.split(", ")) if methods else ()
    return name.group(1), fate, renamed_to


def _parse(text: str, found: _Findings) -> _Parsed:
    parsed = _Parsed({}, 0, [], [], {client: [] for client in CLIENTS})
    section: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if _REFERENCE_DEFINITION.match(line) or any(
            mark in _CODE_SPAN.sub("", line) for mark in _LINK_MARKS
        ):
            found.add("line", f"remove, line {number}: the report holds no link", line=number)
        if number == 1:
            continue
        if _HEADING.match(line):
            if line in HEADINGS:
                if line in parsed.heading_lines:
                    first = parsed.heading_lines[line]
                    found.add(
                        "line",
                        f'remove, line {number}: heading "{line}" repeated (first at line {first})',
                        line=number,
                    )
                else:
                    parsed.heading_lines[line] = number
                section = line
            else:
                found.add(
                    "line",
                    f'remove, line {number}: heading "{line}" is not a report section',
                    line=number,
                )
            continue
        if section == NAMES and line.startswith("|"):
            _parse_table_line(parsed, number, line, found)
        elif section == EXPORTS and line.startswith("- "):
            _parse_export(parsed, number, line, found)
        elif section is not None and section != NAMES and line.startswith("- "):
            _parse_method(parsed, number, line, section.removeprefix("## "), found)
    return parsed


def _malformed(found: _Findings, number: int, line: str, grammar: str) -> None:
    found.add(
        "line",
        f'correct, line {number}: "{line}" does not match the {grammar} grammar',
        line=number,
    )


def _duplicate(found: _Findings, number: int, entry: str, first: int) -> None:
    found.add(
        "line", f"remove, line {number}: duplicate {entry} (first at line {first})", line=number
    )


def _parse_table_line(parsed: _Parsed, number: int, line: str, found: _Findings) -> None:
    parsed.table_lines += 1
    if parsed.table_lines <= 2:
        expected, grammar = (
            (TABLE_HEADER, "table header")
            if parsed.table_lines == 1
            else (TABLE_SEPARATOR, "table separator")
        )
        if line != expected:
            _malformed(found, number, line, grammar)
        return
    row = _parse_row(line)
    if row is None:
        _malformed(found, number, line, "3.4.16 name row")
        return
    first = next((r.line for r in parsed.rows if r.name == row[0]), None)
    if first is not None:
        _duplicate(found, number, f"row for `{row[0]}`", first)
        return
    parsed.rows.append(_Row(*row, line=number))


def _parse_export(parsed: _Parsed, number: int, line: str, found: _Findings) -> None:
    match = _EXPORT.match(line)
    if match is None:
        _malformed(found, number, line, "export")
        return
    name, kind = match.groups()
    first = next((e.line for e in parsed.exports if e.key == name), None)
    if first is not None:
        _duplicate(found, number, f"export `{name}`", first)
        return
    parsed.exports.append(_Listed(name, kind, number))


def _parse_method(parsed: _Parsed, number: int, line: str, client: str, found: _Findings) -> None:
    match = _METHOD.match(line)
    if match is None or match.group(2) != client:
        _malformed(found, number, line, f"{client} method")
        return
    name = match.group(3)
    listed = parsed.methods[client]
    first = next((m.line for m in listed if m.key == name), None)
    if first is not None:
        _duplicate(found, number, f"{client}.{name}", first)
        return
    listed.append(_Listed(name, line, number))


def _structure(text: str, parsed: _Parsed, found: _Findings) -> None:
    lines = text.splitlines()
    if not lines or lines[0] != TITLE:
        found.add("structure", f'correct, line 1: the title must be "{TITLE}"')
    if len(lines) < 2 or lines[1].strip():
        found.add("structure", "correct, line 2: must be blank")
    for heading in HEADINGS:
        if heading not in parsed.heading_lines:
            found.add("structure", f'add, heading "{heading}": missing')
        elif heading == NAMES and parsed.table_lines < 2:
            found.add("structure", f'add, heading "{NAMES}": the table header and separator rows')
    highest = 0
    for heading in HEADINGS:
        number = parsed.heading_lines.get(heading)
        if number is None:
            continue
        if number < highest:
            found.add(
                "line", f'correct, line {number}: heading "{heading}" out of order', line=number
            )
        highest = max(highest, number)


def _clients_text(clients: Iterable[str]) -> str:
    return " and ".join(clients)


def _fates(parsed: _Parsed, surface: Surface, removed: AbstractSet[str], found: _Findings) -> None:
    methods = {
        client: {m.name for m in surface.methods if m.client == client} for client in CLIENTS
    }

    def lacking(name: str) -> list[str]:
        return [client for client in CLIENTS if name not in methods[client]]

    named = {row.name for row in parsed.rows}
    for name in sorted(removed - named):
        found.add("fate", f"add, 3.4.16 name `{name}`: no row")
    for row in parsed.rows:
        if row.name not in removed:
            found.add("fate", f"remove, 3.4.16 name `{row.name}`: not a 3.4.16 name")
    for row in parsed.rows:
        prefix = f"correct, 3.4.16 name `{row.name}`"
        if row.fate == "kept" and (missing := lacking(row.name)):
            found.add(
                "fate",
                f"{prefix}: kept, but `{row.name}` is not a public method"
                f" of {_clients_text(missing)}",
            )
        for method in row.methods:
            if missing := lacking(method):
                found.add(
                    "fate",
                    f"{prefix}: renamed to `{method}`, but `{method}` is not a public method"
                    f" of {_clients_text(missing)}",
                )
        if row.fate == "removed":
            having = [client for client in CLIENTS if row.name in methods[client]]
            if having:
                found.add(
                    "fate",
                    f"{prefix}: removed, but `{row.name}` is a public method"
                    f" of {_clients_text(having)}",
                )


def _exports(parsed: _Parsed, surface: Surface, found: _Findings) -> None:
    listed = {entry.key: entry.value for entry in parsed.exports}
    package = {export.name for export in surface.exports}
    for export in surface.exports:
        if export.name not in listed:
            found.add("export", f"add, export `{export.name}`: {render(export)}")
    for entry in parsed.exports:
        if entry.key not in package:
            found.add("export", f"remove, export `{entry.key}`: not in greenrobin_stocks.__all__")
    for export in surface.exports:
        if export.name in listed and listed[export.name] != export.kind:
            found.add(
                "export",
                f"correct, export `{export.name}`: listed {listed[export.name]},"
                f" package {export.kind}",
            )


def _methods(parsed: _Parsed, surface: Surface, found: _Findings) -> None:
    for client in CLIENTS:
        listed = {entry.key: entry.value for entry in parsed.methods[client]}
        package = [m for m in surface.methods if m.client == client]
        names = {m.name for m in package}
        for m in package:
            if m.name not in listed:
                found.add("method", f"add, {client}.{m.name}: {render(m)}")
        for entry in parsed.methods[client]:
            if entry.key not in names:
                found.add(
                    "method", f"remove, {client}.{entry.key}: not a public method of {client}"
                )
        for m in package:
            if m.name in listed and listed[m.name] != render(m):
                found.add(
                    "method",
                    f"correct, {client}.{m.name}: listed {listed[m.name]}, package {render(m)}",
                )


def compare_report(text: str, surface: Surface, removed: AbstractSet[str]) -> list[str]:
    """Every discrepancy between the report's text and the package, in a fixed order.

    Args:
        text: The report's text.
        surface: The package's surface, as ``read_surface`` reads it.
        removed: The 3.4.16 names, as ``REMOVED_NAMES`` holds them.

    Returns:
        One line per discrepancy, each starting ``add``, ``remove`` or ``correct``; empty
        when the report matches.
    """
    found = _Findings()
    parsed = _parse(text, found)
    _structure(text, parsed, found)
    _fates(parsed, surface, removed, found)
    _exports(parsed, surface, found)
    _methods(parsed, surface, found)
    for problem in surface.problems:
        found.add("reader", f"correct, {problem}")
    return list(found.texts())


def check_report(text: str, surface: Surface, removed: AbstractSet[str]) -> None:
    """Fail once, listing every discrepancy ``compare_report`` finds.

    Raises:
        AssertionError: Headed ``tests/api_diff/report.md differs from the package:``,
            then one discrepancy per line.
    """
    found = compare_report(text, surface, removed)
    if found:
        raise AssertionError("\n".join([FAILURE_HEADER, *found]))
