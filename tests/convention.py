"""Check a function or method against the Checked rules of the public API convention.

``docs/api-convention.md`` marks a rule Checked when a signature alone decides it, read with
whether the callable is a coroutine function.
:func:`assert_follows_convention` takes a function or method, plain or ``async``, and fails
naming every Checked rule its signature breaks, with the subject that breaks it: the method
name, a parameter or the return annotation. It judges what a caller sees: the signature behind
any ``functools.wraps`` decorator, without ``self`` or ``cls``.

An annotation is read where it was written, so it may name something defined only in the
owning class body. A quoted one, and every one under ``from __future__ import annotations``,
is the exception: its text is evaluated in the defining module's globals, on every version, so
a quoted name defined only in a class body doesn't resolve. What the checker can't resolve or
judge fails rather than passes:

>>> assert_follows_convention(42)
Traceback (most recent call last):
...
AssertionError: 42 is not a function or method
"""

import enum
import inspect
import itertools
import re
import sys
import types
import typing
from collections.abc import (
    AsyncIterable,
    AsyncIterator,
    Callable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass
from typing import Any

if sys.version_info >= (3, 14):
    import annotationlib


class _Part(enum.Enum):
    """What a method changes to follow a rule, spelled as the page's Mark lines spell it."""

    METHOD_NAME = "method name"
    PARAMETER_NAME = "parameter name"
    PARAMETER_KIND = "parameter kind"
    PARAMETER_DEFAULT = "parameter default"
    PARAMETER_ANNOTATION = "parameter annotation"
    RETURN_ANNOTATION = "return annotation"


_ANNOTATION_PARTS = frozenset({_Part.PARAMETER_ANNOTATION, _Part.RETURN_ANNOTATION})


@dataclass(frozen=True)
class _Violation:
    """One breach of a rule: the part it concerns, the parameter for a parameter part, why."""

    part: _Part
    parameter: str | None
    detail: str


def _subject(part: _Part, parameter: str | None) -> str:
    """What a message line names before its detail: a parameter, or the part itself."""
    return part.value if parameter is None else f"parameter '{parameter}'"


_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")


@dataclass(frozen=True)
class _Judged:
    """A callable's signature as its caller sees it.

    ``parameters`` exclude the receiver and hold resolved annotations. A parameter whose
    annotation didn't resolve keeps its place, so positional rules see the real positions, and
    ``unresolved`` maps its subject (the parameter's name, or ``None`` for the return
    annotation) to the message line that says why. Only violations of an annotation part are
    withheld for such a subject. ``is_coroutine`` is what R-7 reads: whether the callable
    itself is a coroutine function.
    """

    qualname: str
    name: str
    is_coroutine: bool
    parameters: tuple[inspect.Parameter, ...]
    return_annotation: object
    unresolved: Mapping[str | None, str]


@dataclass(frozen=True)
class _Rule:
    """One Checked rule of the convention page, in signature terms."""

    id: str
    title: str
    parts: tuple[_Part, ...]
    applies: Callable[[_Judged], bool]
    check: Callable[[_Judged], Iterator[_Violation]]


def _is_public(judged: _Judged) -> bool:
    return not judged.name.startswith("_")


def _is_public_or_init(judged: _Judged) -> bool:
    return _is_public(judged) or judged.name == "__init__"


def _check_method_name(judged: _Judged) -> Iterator[_Violation]:
    if not _SNAKE_CASE.fullmatch(judged.name):
        yield _Violation(_Part.METHOD_NAME, None, f"{judged.name!r} is not snake_case")


def _check_parameter_names(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        if parameter.name.startswith("_"):
            continue
        if not _SNAKE_CASE.fullmatch(parameter.name):
            yield _Violation(_Part.PARAMETER_NAME, parameter.name, "is not snake_case")


def _check_options_keyword_only(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        name = parameter.name
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            yield _Violation(_Part.PARAMETER_KIND, name, "is positional-only")
        elif parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            yield _Violation(_Part.PARAMETER_KIND, name, "is a *args parameter")
        elif (
            parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
            and parameter.default is not inspect.Parameter.empty
            and not _is_login_credential(judged, parameter)
        ):
            yield _Violation(_Part.PARAMETER_KIND, name, "has a default but is not keyword-only")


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
        name = parameter.name
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            yield _Violation(_Part.PARAMETER_KIND, name, "is a ** parameter")
            continue
        if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            yield _Violation(_Part.PARAMETER_KIND, name, "is a *args parameter")
            continue
        if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
            yield _Violation(_Part.PARAMETER_KIND, name, "is not keyword-only")
        if parameter.default is inspect.Parameter.empty:
            yield _Violation(_Part.PARAMETER_DEFAULT, name, "has no default")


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


def _is_order_method(judged: _Judged) -> bool:
    return judged.name == "order" or judged.name.startswith("order_")


def _is_account_method(judged: _Judged) -> bool:
    is_order = _is_order_method(judged) and "crypto" not in judged.name
    takes_account = any(p.name == "account_number" for p in judged.parameters)
    return is_order or (_is_public(judged) and takes_account)


def _check_account_number(judged: _Judged) -> Iterator[_Violation]:
    name = "account_number"
    parameter = next((p for p in judged.parameters if p.name == name), None)
    if parameter is None:
        missing = "is missing: it must be keyword-only, with default None"
        yield _Violation(_Part.PARAMETER_NAME, name, missing)
        return
    if parameter.kind is not inspect.Parameter.KEYWORD_ONLY:
        yield _Violation(_Part.PARAMETER_KIND, name, "is not keyword-only")
    if parameter.default is not None:
        yield _Violation(_Part.PARAMETER_DEFAULT, name, "does not default to None")
    if judged.name in _ACCOUNT_COLLECTIONS:
        if parameter.annotation != str | Sequence[str] | None:
            detail = "is not annotated str | Sequence[str] | None"
            yield _Violation(_Part.PARAMETER_ANNOTATION, name, detail)
    elif parameter.annotation != str | None:
        yield _Violation(_Part.PARAMETER_ANNOTATION, name, "is not annotated str | None")


# The choice arguments: the one list a new choice argument (A-7's sense) must join.
_CHOICE_PARAMETERS = frozenset(
    {
        "amount_in",
        "bounds",
        "direction",
        "interval",
        "market_hours",
        "option_type",
        "order_type",
        "position_effect",
        "price_type",
        "side",
        "span",
        "state",
        "time_in_force",
        "trail_type",
        "type_profit",
    }
)


def _check_choice_annotations(judged: _Judged) -> Iterator[_Violation]:
    is_order = _is_order_method(judged)
    for parameter in judged.parameters:
        if parameter.name in _CHOICE_PARAMETERS:
            detail = _choice_annotation_fault(parameter.annotation, is_order=is_order)
            if detail is not None:
                yield _Violation(_Part.PARAMETER_ANNOTATION, parameter.name, detail)
        elif parameter.kind is inspect.Parameter.VAR_KEYWORD:
            yield from _check_keyword_choices(parameter, is_order=is_order)


def _check_keyword_choices(parameter: inspect.Parameter, *, is_order: bool) -> Iterator[_Violation]:
    """Judge each choice key of a ``**kwargs: Unpack[TypedDict]`` parameter."""
    if typing.get_origin(parameter.annotation) is not typing.Unpack:
        return
    # Imported here: the signature check's child imports this module beside a package built
    # for its own tests, which has no such name.
    from greenrobin_stocks import StockOrderFilters  # noqa: PLC0415

    keywords = typing.get_args(parameter.annotation)[0]
    # Its keys share names with choices but match Robinhood's value for equality: no value is
    # refused for being outside a fixed list, so none is a choice in A-7's sense.
    if keywords is StockOrderFilters:
        return
    try:
        hints = typing.get_type_hints(keywords)
    except Exception as exc:
        detail = f"cannot resolve its keys' annotations: {type(exc).__name__}: {exc}"
        yield _Violation(_Part.PARAMETER_ANNOTATION, parameter.name, detail)
        return
    for key, annotation in hints.items():
        if key in _CHOICE_PARAMETERS:
            fault = _choice_annotation_fault(annotation, is_order=is_order)
            if fault is not None:
                detail = f"key {key!r} {fault}"
                yield _Violation(_Part.PARAMETER_ANNOTATION, parameter.name, detail)


def _choice_annotation_fault(annotation: object, *, is_order: bool) -> str | None:
    """Why a choice's annotation breaks A-8, or ``None`` when it follows it."""
    if is_order:
        return None if annotation is str else "is not annotated str, as an order's choice is"
    members = (
        typing.get_args(annotation)
        if typing.get_origin(annotation) in (typing.Union, types.UnionType)
        else (annotation,)
    )
    choices = [member for member in members if member is not types.NoneType]
    if len(choices) == 1 and _is_str_literal(choices[0]):
        return None
    return "is not annotated with one Literal of its values, as a read's choice is"


def _is_str_literal(annotation: object) -> bool:
    return typing.get_origin(annotation) is typing.Literal and all(
        isinstance(value, str) for value in typing.get_args(annotation)
    )


def _without_metadata(annotation: object) -> object:
    """``annotation`` without the metadata of an ``Annotated`` type, which is not a type."""
    if typing.get_origin(annotation) is typing.Annotated:
        return typing.get_args(annotation)[0]
    return annotation


def _type_arguments(annotation: object) -> tuple[object, ...]:
    """The types among ``annotation``'s arguments.

    A ``Literal``'s values are not types, and an ``Annotated`` type's only type is its first
    argument.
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


@dataclass(frozen=True)
class _UnevaluableAlias:
    """Where the value of a type alias would be: the alias's value raised when read."""

    name: str
    error: Exception


def _types_within(annotation: object) -> Iterator[object]:
    """``annotation``, then every type within it, read through each type alias.

    A type alias made with the ``type`` statement, bare or subscripted, is followed into its
    value once, so a cyclic alias ends the walk. An alias whose value raises gives an
    :class:`_UnevaluableAlias` in its value's place. R-3 and R-7 don't use this walk: they read
    an annotation as written.
    """
    entered: set[object] = set()

    def walk(node: object) -> Iterator[object]:
        yield node
        for argument in _type_arguments(node):
            yield from walk(argument)
        aliased = _alias_value(node)
        if aliased is not None and aliased[0] not in entered:
            entered.add(aliased[0])
            yield from walk(aliased[1])

    return walk(annotation)


def _alias_value(annotation: object) -> tuple[object, object] | None:
    """The ``type``-statement alias ``annotation`` is or subscripts, and its value; else ``None``."""
    if sys.version_info < (3, 12):
        return None
    alias = typing.get_origin(annotation) or annotation
    if not isinstance(alias, typing.TypeAliasType):
        return None
    try:
        return alias, alias.__value__
    except Exception as exc:
        return alias, _UnevaluableAlias(alias.__name__, exc)


def _mentions_any(annotation: object) -> bool:
    # An alias whose value can't be read ends its branch: its subject is unresolved, so a line
    # judging it is withheld.
    return any(node is Any for node in _types_within(annotation))


def _check_return_type(judged: _Judged) -> Iterator[_Violation]:
    if judged.return_annotation is inspect.Signature.empty:
        yield _Violation(_Part.RETURN_ANNOTATION, None, "is missing")
    elif _mentions_any(judged.return_annotation):
        yield _Violation(_Part.RETURN_ANNOTATION, None, "mentions typing.Any")


def _takes_input_symbols(judged: _Judged) -> bool:
    # A stream takes input_symbols too, but its result arrives over time (R-7), not as a list.
    return (
        _is_public(judged)
        and any(p.name == "input_symbols" for p in judged.parameters)
        and _stream_class(judged) is None
    )


def _check_returns_list(judged: _Judged) -> Iterator[_Violation]:
    if typing.get_origin(_without_metadata(judged.return_annotation)) is not list:
        yield _Violation(_Part.RETURN_ANNOTATION, None, "is not list[...]")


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
        detail = f"is not {spelling}, and the method is {method}"
        yield _Violation(_Part.RETURN_ANNOTATION, None, detail)
    elif missing:
        detail = f"is a stream without {', '.join(missing)}"
        yield _Violation(_Part.RETURN_ANNOTATION, None, detail)


_RETURN_TYPE_SWITCHES = frozenset({"info", "jsonify", "jsonify_data"})


def _check_no_return_type_switch(judged: _Judged) -> Iterator[_Violation]:
    for parameter in judged.parameters:
        if parameter.name in _RETURN_TYPE_SWITCHES:
            yield _Violation(_Part.PARAMETER_NAME, parameter.name, "is not allowed")


# Transcribed from docs/api-convention.md: every rule it marks Checked, in page order.
# test_rule_table_matches_page ties each rule's ID, title and parts to the page; nothing ties a
# rule's check to what the rule requires, or `applies` to its Applies to line, so a change of
# either on the page is made here by hand.
_RULES: tuple[_Rule, ...] = (
    _Rule(
        id="N-1",
        title="Method names are snake_case",
        parts=(_Part.METHOD_NAME,),
        applies=_is_public,
        check=_check_method_name,
    ),
    _Rule(
        id="N-2",
        title="Parameter names are snake_case",
        parts=(_Part.PARAMETER_NAME,),
        applies=_is_public_or_init,
        check=_check_parameter_names,
    ),
    _Rule(
        id="A-2",
        title="Options are keyword-only",
        parts=(_Part.PARAMETER_KIND,),
        applies=_is_public_or_init,
        check=_check_options_keyword_only,
    ),
    _Rule(
        id="A-3",
        title="Constructors take keyword-only settings",
        parts=(_Part.PARAMETER_KIND, _Part.PARAMETER_DEFAULT),
        applies=_is_client_init,
        check=_check_constructor_settings,
    ),
    _Rule(
        id="A-4",
        title="Every account method takes account_number, and no account_number means the default",
        parts=(
            _Part.PARAMETER_NAME,
            _Part.PARAMETER_KIND,
            _Part.PARAMETER_DEFAULT,
            _Part.PARAMETER_ANNOTATION,
        ),
        applies=_is_account_method,
        check=_check_account_number,
    ),
    _Rule(
        id="A-8",
        title="A read's choice is a Literal, an order's a str",
        parts=(_Part.PARAMETER_ANNOTATION,),
        applies=_is_public,
        check=_check_choice_annotations,
    ),
    _Rule(
        id="R-2",
        title="Every method declares a concrete return type",
        parts=(_Part.RETURN_ANNOTATION,),
        applies=_is_public,
        check=_check_return_type,
    ),
    _Rule(
        id="R-3",
        title="Several tickers give a list",
        parts=(_Part.RETURN_ANNOTATION,),
        applies=_takes_input_symbols,
        check=_check_returns_list,
    ),
    _Rule(
        id="R-5",
        title="No info, jsonify or jsonify_data parameter",
        parts=(_Part.PARAMETER_NAME,),
        applies=_is_public_or_init,
        check=_check_no_return_type_switch,
    ),
    _Rule(
        id="R-7",
        title="A result that arrives over time is a stream the caller may close; closing its client ends it",
        parts=(_Part.RETURN_ANNOTATION,),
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
            judged qualname; each broken rule then gets a line
            ``<ID> <title>: <subject>: <detail>``, the subject being ``method name``,
            ``parameter '<name>'`` or ``return annotation``.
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
        for violation in rule.check(judged):
            if not _is_withheld(violation, judged):
                subject = _subject(violation.part, violation.parameter)
                yield f"{rule.id} {rule.title}: {subject}: {violation.detail}"


def _is_withheld(violation: _Violation, judged: _Judged) -> bool:
    # A line judging an annotation that didn't resolve would judge its text.
    return violation.part in _ANNOTATION_PARTS and violation.parameter in judged.unresolved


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

    annotations = _by_subject(parameters, signature.return_annotation)
    undefined = _undefined_names(annotations)
    if undefined:
        # Evaluated as a quoted annotation's text is, it fails with the line a quoted one gives.
        text = _signature(obj, as_text=True)
        written = _by_subject(text.parameters.values(), text.return_annotation)
        annotations |= {subject: written[subject] for subject in undefined}
    resolved, unresolved = _resolve_subjects(annotations, globalns, undefined)
    return _Judged(
        qualname=qualname,
        name=obj.__name__,
        is_coroutine=inspect.iscoroutinefunction(obj),
        parameters=tuple(p.replace(annotation=resolved[p.name]) for p in parameters),
        return_annotation=resolved[None],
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


def _signature(obj: Callable[..., object], *, as_text: bool = False) -> inspect.Signature:
    """``obj``'s signature; on Python 3.14, with each annotation as text if ``as_text``."""
    if sys.version_info >= (3, 14):
        # FORWARDREF evaluates each annotation in its own scope, a class body included, and
        # leaves a name it can't find a ForwardRef where the default format would raise.
        form = annotationlib.Format.STRING if as_text else annotationlib.Format.FORWARDREF
        return inspect.signature(obj, annotation_format=form)
    return inspect.signature(obj)


def _by_subject(
    parameters: Iterable[inspect.Parameter], return_annotation: object
) -> dict[str | None, object]:
    """Each subject's annotation: a parameter's under its name, the return's under ``None``."""
    annotations: dict[str | None, object] = {p.name: p.annotation for p in parameters}
    annotations[None] = return_annotation
    return annotations


def _undefined_names(annotations: Mapping[str | None, object]) -> dict[str | None, str]:
    """On Python 3.14, the first ``ForwardRef``'s name in each subject's annotation holding one.

    There annotations are read in FORWARDREF format, which leaves a ``ForwardRef`` for a name
    it can't find (and for a quoted name inside a ``typing`` generic). Before 3.14 a
    ``ForwardRef`` is a quoted name, which :func:`_resolve` reports.
    """
    if sys.version_info < (3, 14):
        return {}
    undefined: dict[str | None, str] = {}
    for subject, annotation in annotations.items():
        for node in _types_within(annotation):
            if isinstance(node, typing.ForwardRef):
                undefined[subject] = node.__forward_arg__
                break
    return undefined


def _resolve_subjects(
    annotations: dict[str | None, object],
    globalns: dict[str, Any],
    undefined: Mapping[str | None, str],
) -> tuple[dict[str | None, object], dict[str | None, str]]:
    """Resolve the annotation of each subject: a parameter's name, or ``None`` for the return.

    ``undefined`` maps each subject whose annotation, read where it was written, names
    something undefined to that name; such a subject doesn't resolve even if its text does.

    Returns:
        Each subject's annotation, resolved where it resolves and as written where it doesn't,
        and for each subject that doesn't, the message line that says why.
    """
    resolved: dict[str | None, object] = {}
    unresolved: dict[str | None, str] = {}
    for subject, annotation in annotations.items():
        resolved[subject], reason = _resolve(annotation, globalns)
        if reason is None and subject in undefined:
            resolved[subject] = annotation
            reason = f"the name {undefined[subject]!r} in it is not defined"
        if reason is not None:
            part = _Part.RETURN_ANNOTATION if subject is None else _Part.PARAMETER_ANNOTATION
            label = _subject(part, subject)
            unresolved[subject] = f"{label}: cannot resolve annotation {annotation!r}: {reason}"
    return resolved, unresolved


def _resolve(annotation: object, globalns: dict[str, Any]) -> tuple[object, str | None]:
    """Evaluate a string annotation.

    Returns:
        The resolved annotation and ``None``, or ``annotation`` as written and why it doesn't
        resolve. An annotation with a quoted name, or a type alias whose value can't be
        evaluated, inside it doesn't resolve either.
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
    reason = _unevaluated_inside(resolved)
    if reason is not None:
        return annotation, reason
    return resolved, None


def _unevaluated_inside(annotation: object) -> str | None:
    """Why a type within ``annotation`` is left unevaluated, or ``None``.

    Evaluating an annotation leaves a quoted name inside it unevaluated, as a string or a
    ``ForwardRef`` (``list["Quote"]``), and left so it would hide an ``Any`` from R-2; so would
    a type alias whose value can't be evaluated.
    """
    for node in itertools.islice(_types_within(annotation), 1, None):
        if isinstance(node, str):
            return f"the quoted name {node!r} inside it is not evaluated"
        if isinstance(node, typing.ForwardRef):
            return f"the quoted name {node.__forward_arg__!r} inside it is not evaluated"
        if isinstance(node, _UnevaluableAlias):
            error = f"{type(node.error).__name__}: {node.error}"
            return f"the type alias {node.name!r} inside it cannot be evaluated: {error}"
    return None
