"""The package's public surface as plain records, and each record's report line.

:func:`read_surface` reads the imported ``greenrobin_stocks``: its exports with their kinds,
and every public method of ``Client`` and ``AsyncClient`` with its parameters, return
annotation and coroutine flag, as text. :func:`render` turns one record into its line in
``tests/api_diff/report.md``. The API diff report's check compares those lines with the
report.

Text is built from resolved objects by fixed rules, never from ``str(inspect.signature())``,
whose output names private module paths and differs between interpreters. A package class
reads as its exported name, any other class by a public module path checked to resolve to
it. A value the rules can't write reads as ``<no stable text>`` and adds one problem naming
the method, so the check fails on it rather than guessing.

No file is read and nothing is sent: everything comes from the imported package.
"""

import decimal
import enum
import importlib
import inspect
import types
import typing
from collections.abc import Callable, Mapping
from dataclasses import dataclass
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
_SCALARS: tuple[type, ...] = (types.NoneType, bool, int, float, str, decimal.Decimal)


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

    @property
    def models(self) -> tuple[str, ...]:
        """The names of the exported model classes, in export order."""
        return tuple(export.name for export in self.exports if export.kind == "model")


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
    methods: list[Method] = []
    problems: list[str] = []
    for client, cls in (("Client", Client), ("AsyncClient", AsyncClient)):
        read, found = read_methods(cls, client=client, owned=package_owned, exported=exported)
        methods += read
        problems += found
    return Surface(tuple(exports), tuple(methods), tuple(problems))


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
    text = _Text(owned, exported)
    methods: list[Method] = []
    problems: list[str] = []
    for name in handed_over(cls, owned=owned):
        method, found = _read_method(cls, name, client, text)
        methods.append(method)
        problems += found
    return tuple(methods), tuple(problems)


def _read_method(cls: type, name: str, client: str, text: "_Text") -> tuple[Method, list[str]]:
    label = f"{client}.{name}"
    attribute = getattr(cls, name)
    coroutine = inspect.iscoroutinefunction(attribute)
    try:
        signature = inspect.signature(attribute, eval_str=True)
    except Exception as exc:
        problem = f"{label}: annotations do not resolve: {type(exc).__name__}: {exc}"
        return Method(client, name, (), None, coroutine), [problem]
    found: list[str] = []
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
        found.append(f"{label}: the rendered line does not read - `...`: {line}")
    elif "`" in line[len("- `") : -1]:
        found.append(f"{label}: the rendered line holds a backtick")
    return method, found


def _optional(
    value: object, write: Callable[[object], str], found: list[str], what: str
) -> str | None:
    if value is inspect.Parameter.empty:
        return None
    try:
        return write(value)
    except _NoStableText as exc:
        found.append(f"{what} has no stable text: {exc}")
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
