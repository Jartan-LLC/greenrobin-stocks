"""Check a function or method against the Checked rules of the public API convention.

``docs/api-convention.md`` marks a rule Checked when a signature alone decides it, read with
whether the callable is a coroutine function.
:func:`assert_follows_convention` takes a function or method, plain or ``async``, and fails
naming every Checked rule its signature breaks, with the part that breaks it. It judges what a
caller sees: the signature behind any ``functools.wraps`` decorator, without ``self`` or
``cls``.

A string annotation is evaluated in the defining module's globals, and on Python 3.14 every
annotation is, so there a name defined only in a class body doesn't resolve. What the checker
can't resolve or judge fails rather than passes:

>>> assert_follows_convention(42)
Traceback (most recent call last):
...
AssertionError: 42 is not a function or method
"""

import inspect
import re
import sys
import types
import typing
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

if sys.version_info >= (3, 14):
    import annotationlib

# (part, detail): the part spelled as the message spells it.
_Violation = tuple[str, str]

_RETURN_ANNOTATION = "return annotation"

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")


@dataclass(frozen=True)
class _Judged:
    """A callable's signature as its caller sees it.

    ``parameters`` exclude the receiver and hold resolved annotations. A parameter whose
    annotation didn't resolve keeps its place, so positional rules see the real positions, and
    ``unresolved`` maps its part spelling to the message line that says why. Only the lines of
    rules that read an annotation are withheld for such a part. ``is_coroutine`` is what R-7
    reads: whether the callable itself is a coroutine function.
    """

    qualname: str
    name: str
    is_coroutine: bool
    parameters: tuple[inspect.Parameter, ...]
    return_annotation: object
    unresolved: Mapping[str, str]


@dataclass(frozen=True)
class _Rule:
    """One Checked rule of the convention page, in signature terms."""

    id: str
    title: str
    parts: tuple[str, ...]
    applies: Callable[[_Judged], bool]
    check: Callable[[_Judged], Iterator[_Violation]]


def _is_public(judged: _Judged) -> bool:
    return not judged.name.startswith("_")


def _is_public_or_init(judged: _Judged) -> bool:
    return _is_public(judged) or judged.name == "__init__"


def _parameter_part(name: str) -> str:
    return f"parameter '{name}'"


def _check_method_name(judged: _Judged) -> Iterator[_Violation]:
    if not _SNAKE_CASE.fullmatch(judged.name):
        yield "method name", f"{judged.name!r} is not snake_case"


def _check_parameter_names(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        if not _SNAKE_CASE.fullmatch(parameter.name):
            yield _parameter_part(parameter.name), "is not snake_case"


def _check_options_keyword_only(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        part = _parameter_part(parameter.name)
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            yield part, "is positional-only"
        elif parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            yield part, "is a *args parameter"
        elif (
            parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
            and parameter.default is not inspect.Parameter.empty
            and not _is_login_credential(judged, parameter)
        ):
            yield part, "has a default but is not keyword-only"


def _is_login_credential(judged: _Judged, parameter: inspect.Parameter) -> bool:
    return judged.name == "login" and parameter.name in {"username", "password"}


def _is_client_init(judged: _Judged) -> bool:
    # A match is a method: a bound method is one, and a plain function's owner is resolved to a
    # class or the judgment fails.
    return judged.qualname.split(".")[-2:] in (
        ["Client", "__init__"],
        ["AsyncClient", "__init__"],
    )


def _check_constructor_settings(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        part = _parameter_part(parameter.name)
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            yield part, "is a ** parameter"
            continue
        if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            yield part, "is a *args parameter"
            continue
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            yield part, "is not keyword-only"
        if parameter.default is inspect.Parameter.empty:
            yield part, "has no default"


# The collection methods: the one list a new method that takes several accounts must join.
_ACCOUNT_COLLECTIONS = frozenset(
    {
        "cancel_all_option_orders",
        "cancel_all_stock_orders",
        "download_all_documents",
        "export_completed_option_orders",
        "export_completed_stock_orders",
        "find_stock_orders",
        "get_aggregate_open_positions",
        "get_aggregate_positions",
        "get_all_open_option_orders",
        "get_all_open_stock_orders",
        "get_all_option_orders",
        "get_all_option_positions",
        "get_all_positions",
        "get_all_stock_orders",
        "get_dividends",
        "get_documents",
        "get_events",
        "get_open_option_positions",
        "get_open_stock_positions",
        "get_tax_lots",
        "get_total_dividends",
    }
)


def _is_account_method(judged: _Judged) -> bool:
    name = judged.name
    is_order = (name == "order" or name.startswith("order_")) and "crypto" not in name
    takes_account = any(p.name == "account_number" for p in judged.parameters)
    return is_order or (_is_public(judged) and takes_account)


def _check_account_number(judged: _Judged) -> Iterator[_Violation]:
    part = _parameter_part("account_number")
    parameter = next((p for p in judged.parameters if p.name == "account_number"), None)
    if parameter is None:
        yield part, "is missing: it must be keyword-only, with default None"
        return
    if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
        yield part, "is not keyword-only"
    if parameter.default is not None:
        yield part, "does not default to None"
    # _violation_lines skips only the return annotation's unresolved part; this rule reads a
    # parameter annotation, so it skips its own.
    if part in judged.unresolved:
        return
    if judged.name in _ACCOUNT_COLLECTIONS:
        if parameter.annotation != str | Sequence[str] | None:
            yield part, "is not annotated str | Sequence[str] | None"
    elif parameter.annotation != str | None:
        yield part, "is not annotated str | None"


def _without_metadata(annotation: object) -> object:
    """``annotation`` without the metadata of an ``Annotated`` type, which is not a type."""
    if typing.get_origin(annotation) is typing.Annotated:
        return typing.get_args(annotation)[0]
    return annotation


def _type_arguments(annotation: object) -> tuple[object, ...]:
    """The types among ``annotation``'s arguments.

    A ``Literal``'s values are not types, and an ``Annotated`` type's only type is its first
    argument. An alias made with the ``type`` statement is not unwrapped, so an ``Any`` inside
    one passes R-2.
    """
    # A Callable's parameter list arrives as a list among its arguments.
    if isinstance(annotation, list):
        return tuple(typing.cast("list[object]", annotation))
    origin = typing.get_origin(annotation)
    if origin is typing.Literal:
        return ()
    if origin is typing.Annotated:
        return typing.get_args(annotation)[:1]
    return typing.get_args(annotation)


def _mentions_any(annotation: object) -> bool:
    return annotation is Any or any(_mentions_any(arg) for arg in _type_arguments(annotation))


def _check_return_type(judged: _Judged) -> Iterator[_Violation]:
    if judged.return_annotation is inspect.Signature.empty:
        yield _RETURN_ANNOTATION, "is missing"
    elif _mentions_any(judged.return_annotation):
        yield _RETURN_ANNOTATION, "mentions typing.Any"


def _takes_input_symbols(judged: _Judged) -> bool:
    # A stream takes input_symbols too, but its result arrives over time (R-7), not as a list.
    return (
        _is_public(judged)
        and any(p.name == "input_symbols" for p in judged.parameters)
        and _stream_class(judged) is None
    )


def _check_returns_list(judged: _Judged) -> Iterator[_Violation]:
    if typing.get_origin(_without_metadata(judged.return_annotation)) is not list:
        yield _RETURN_ANNOTATION, "is not list[...]"


def _stream_class(judged: _Judged) -> type | None:
    """The class of a return annotation whose results arrive over time, or ``None``."""
    annotation = _without_metadata(judged.return_annotation)
    cls = typing.get_origin(annotation) or annotation
    if not isinstance(cls, type):
        return None
    # Kept apart from ``cls``, which issubclass narrows to a partly unknown generic.
    stream: type = cls
    return stream if issubclass(cls, Iterator | AsyncIterable) else None


def _returns_over_time(judged: _Judged) -> bool:
    return _is_public(judged) and _stream_class(judged) is not None


_SYNC_STREAM = (Iterator, "an iterator", ("close", "__enter__", "__exit__"))
_ASYNC_STREAM = (AsyncIterator, "an asynchronous iterator", ("aclose", "__aenter__", "__aexit__"))


def _check_stream(judged: _Judged) -> Iterator[_Violation]:
    stream = _stream_class(judged)
    if stream is None:
        return
    kind, spelling, members = _ASYNC_STREAM if judged.is_coroutine else _SYNC_STREAM
    method = "a coroutine function" if judged.is_coroutine else "not a coroutine function"
    missing = [f"{member}()" for member in members if not callable(getattr(stream, member, None))]
    if not issubclass(stream, kind):
        yield _RETURN_ANNOTATION, f"is not {spelling}, and the method is {method}"
    elif missing:
        yield _RETURN_ANNOTATION, f"is a stream without {', '.join(missing)}"


_RETURN_TYPE_SWITCHES = frozenset({"info", "jsonify", "jsonify_data"})


def _check_no_return_type_switch(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        if parameter.name in _RETURN_TYPE_SWITCHES:
            yield _parameter_part(parameter.name), "is not allowed"


# Transcribed from docs/api-convention.md: every rule it marks Checked, in page order.
# test_rule_table_matches_page ties each rule's ID, title and parts to the page; nothing ties a
# rule's check to what the rule requires, or `applies` to its Applies to line, so a change of
# either on the page is made here by hand.
_RULES: tuple[_Rule, ...] = (
    _Rule(
        id="N-1",
        title="Method names are snake_case",
        parts=("method name",),
        applies=_is_public,
        check=_check_method_name,
    ),
    _Rule(
        id="N-2",
        title="Parameter names are snake_case",
        parts=("parameter name",),
        applies=_is_public_or_init,
        check=_check_parameter_names,
    ),
    _Rule(
        id="A-2",
        title="Options are keyword-only",
        parts=("parameter kind",),
        applies=_is_public_or_init,
        check=_check_options_keyword_only,
    ),
    _Rule(
        id="A-3",
        title="Constructors take keyword-only settings",
        parts=("parameter kind", "parameter default"),
        applies=_is_client_init,
        check=_check_constructor_settings,
    ),
    _Rule(
        id="A-4",
        title="Every account method takes account_number, and no account_number means the default",
        parts=("parameter name", "parameter kind", "parameter default", "parameter annotation"),
        applies=_is_account_method,
        check=_check_account_number,
    ),
    _Rule(
        id="R-2",
        title="Every method declares a concrete return type",
        parts=(_RETURN_ANNOTATION,),
        applies=_is_public,
        check=_check_return_type,
    ),
    _Rule(
        id="R-3",
        title="Several tickers give a list",
        parts=(_RETURN_ANNOTATION,),
        applies=_takes_input_symbols,
        check=_check_returns_list,
    ),
    _Rule(
        id="R-5",
        title="No info, jsonify or jsonify_data parameter",
        parts=("parameter name",),
        applies=_is_public_or_init,
        check=_check_no_return_type_switch,
    ),
    _Rule(
        id="R-7",
        title="A result that arrives over time is a stream the caller closes",
        parts=(_RETURN_ANNOTATION,),
        applies=_returns_over_time,
        check=_check_stream,
    ),
)


def assert_follows_convention(obj: object) -> None:
    """Assert that ``obj`` follows every Checked rule of the convention that applies to it.

    Args:
        obj: A function or method, ``def`` or ``async def``, bound or taken from its class.

    Raises:
        AssertionError: ``obj`` breaks a Checked rule, has an annotation that doesn't resolve,
            or can't be judged. For a function or method, the first line of the message is the
            judged qualname; each broken rule then gets a line ``<ID> <title>: <part>: <detail>``.
    """
    judged = _judge(obj)
    lines = [*judged.unresolved.values(), *_violation_lines(judged)]
    if lines:
        raise _judgment_error(judged.qualname, *lines)


def _judgment_error(qualname: str, *lines: str) -> AssertionError:
    return AssertionError("\n".join([qualname, *lines]))


def _violation_lines(judged: _Judged) -> Iterator[str]:
    for rule in _RULES:
        if not rule.applies(judged):
            continue
        # rule.parts holds the page's Mark categories, which match a printed part only for the
        # return annotation: a Checked rule that reads a parameter annotation skips its own
        # unresolved part, as A-4 does.
        reads_annotation = _RETURN_ANNOTATION in rule.parts
        for part, detail in rule.check(judged):
            # A line judging an annotation that didn't resolve would judge its text.
            if not (reads_annotation and part in judged.unresolved):
                yield f"{rule.id} {rule.title}: {part}: {detail}"


def _judge(obj: object) -> _Judged:
    """Classify ``obj`` and read its signature, or fail saying why it can't be judged."""
    if inspect.ismethod(obj):
        func: object = obj.__func__
        drops_receiver = False
    elif inspect.isfunction(obj):
        func = obj
        drops_receiver = _takes_receiver(obj)
    else:
        msg = f"{obj!r} is not a function or method"
        raise AssertionError(msg)

    qualname = obj.__qualname__
    try:
        signature = _signature(obj)
    except (ValueError, TypeError) as exc:
        raise _judgment_error(qualname, f"{obj!r}: cannot read its signature: {exc}") from exc

    globalns: dict[str, Any] = getattr(
        inspect.unwrap(typing.cast("Callable[..., object]", func)), "__globals__", {}
    )
    parameters = list(signature.parameters.values())
    if drops_receiver:
        parameters = parameters[1:]

    annotations = {_parameter_part(p.name): p.annotation for p in parameters}
    annotations[_RETURN_ANNOTATION] = signature.return_annotation
    resolved, unresolved = _resolve_parts(annotations, globalns)
    return _Judged(
        qualname=qualname,
        name=obj.__name__,
        is_coroutine=inspect.iscoroutinefunction(obj),
        parameters=tuple(
            p.replace(annotation=resolved[_parameter_part(p.name)]) for p in parameters
        ),
        return_annotation=resolved[_RETURN_ANNOTATION],
        unresolved=unresolved,
    )


def _takes_receiver(func: types.FunctionType) -> bool:
    """Whether ``func``'s first parameter is a receiver: it is a method, and not a staticmethod.

    Raises:
        AssertionError: When that can't be told: its class is defined inside a function, isn't
            reachable from its module, or has no attribute of its name.
    """
    qualname = func.__qualname__
    segments = qualname.split(".")
    if len(segments) == 1 or segments[-2] == "<locals>":
        return False

    unknown = f"cannot determine whether {qualname} takes a receiver"
    if "<locals>" in segments:
        raise _judgment_error(qualname, f"{unknown}: its class is defined inside a function")
    owner: object = sys.modules.get(func.__module__)
    for segment in segments[:-1]:
        owner = getattr(owner, segment, None)
        if not inspect.isclass(owner):
            reason = f"{segment!r} is not a class reachable from module {func.__module__!r}"
            raise _judgment_error(qualname, f"{unknown}: {reason}")
    missing = object()
    attribute = inspect.getattr_static(owner, segments[-1], missing)
    if attribute is missing:
        raise _judgment_error(qualname, f"{unknown}: its class has no attribute {segments[-1]!r}")
    return not isinstance(attribute, staticmethod)


def _signature(obj: Callable[..., object]) -> inspect.Signature:
    if sys.version_info >= (3, 14):
        # 3.14 evaluates annotations by default and raises on the first undefined name.
        return inspect.signature(obj, annotation_format=annotationlib.Format.STRING)
    return inspect.signature(obj)


def _resolve_parts(
    annotations: dict[str, object], globalns: dict[str, Any]
) -> tuple[dict[str, object], dict[str, str]]:
    """Resolve the annotation of each part.

    Returns:
        Each part's annotation, resolved where it resolves and as written where it doesn't, and
        for each part that doesn't, the message line that says why.
    """
    resolved: dict[str, object] = {}
    unresolved: dict[str, str] = {}
    for part, annotation in annotations.items():
        resolved[part], reason = _resolve(annotation, globalns)
        if reason is not None:
            unresolved[part] = f"{part}: cannot resolve annotation {annotation!r}: {reason}"
    return resolved, unresolved


def _resolve(annotation: object, globalns: dict[str, Any]) -> tuple[object, str | None]:
    """Evaluate a string annotation.

    Returns:
        The resolved annotation and ``None``, or ``annotation`` as written and why it doesn't
        resolve. An annotation with a quoted name inside it doesn't resolve either.
    """
    resolved = annotation
    if isinstance(annotation, str):
        try:
            # The text is the test author's own source, evaluated where it was written.
            resolved = eval(annotation, globalns)  # noqa: S307
            # Under `from __future__ import annotations`, a quoted annotation arrives quoted twice.
            if isinstance(resolved, str):
                resolved = eval(resolved, globalns)  # noqa: S307
        except Exception as exc:
            return annotation, f"{type(exc).__name__}: {exc}"
    nested = _nested_forward_reference(resolved)
    if nested is not None:
        return annotation, f"the quoted name {nested!r} inside it is not evaluated"
    return resolved, None


def _nested_forward_reference(annotation: object) -> str | None:
    """The first quoted name among ``annotation``'s arguments, or ``None``.

    Evaluating an annotation leaves a quoted name inside it unevaluated, as a string or a
    ``ForwardRef`` (``list["Quote"]``), and left so it would hide an ``Any`` from R-2.
    """
    for argument in _type_arguments(annotation):
        if isinstance(argument, str):
            return argument
        if isinstance(argument, typing.ForwardRef):
            return argument.__forward_arg__
        nested = _nested_forward_reference(argument)
        if nested is not None:
            return nested
    return None
