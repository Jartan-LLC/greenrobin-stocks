"""Whole-surface checks: public callables against the convention, and the two clients' parity.

Both functions read the classes when they run, so a method, model or exception an area adds
through its slot is checked with no edit to the test that calls them.

- :func:`assert_convention` hands ``tests.convention.assert_follows_convention`` every
  public method and every ``__init__`` a class resolves to a definition in one of the
  package's own classes. Members defined outside the package (``object``, ``Exception``, a
  stdlib base) and private names are not handed over.
- :func:`assert_parity` compares ``Client`` and ``AsyncClient``: the same public method
  names, the same parameters (name, order, kind, default and resolved annotation), coroutine
  methods on the async client only, and constructors equal but for ``http_client``'s type.
  Return annotations are not compared; the harness compares results.

A failure names every break at once, so an area sees them all in one run.
"""

import inspect
from collections.abc import Callable, Iterable, Iterator

from tests.convention import assert_follows_convention

Owned = Callable[[type], bool]

PACKAGE = "greenrobin_stocks"


def package_owned(cls: type) -> bool:
    """Whether the package defines ``cls``."""
    return cls.__module__ == PACKAGE or cls.__module__.startswith(f"{PACKAGE}.")


def _anything_but_object(cls: type) -> bool:
    return cls is not object


def _definers(cls: type) -> dict[str, type]:
    """Each name ``cls`` has, mapped to the class of its MRO that attribute lookup finds it in."""
    definers: dict[str, type] = {}
    for klass in cls.__mro__:
        for name in vars(klass):
            definers.setdefault(name, klass)
    return definers


def handed_over(cls: type, *, owned: Owned) -> list[str]:
    """The names of ``cls``'s public methods and ``__init__`` that an owned class defines."""
    return sorted(
        name
        for name, definer in _definers(cls).items()
        if (name == "__init__" or not name.startswith("_"))
        and owned(definer)
        and _is_method(vars(definer)[name])
    )


def _is_method(value: object) -> bool:
    return inspect.isfunction(value) or isinstance(value, staticmethod | classmethod)


def assert_convention(classes: Iterable[type], *, owned: Owned) -> None:
    """Assert that each class's public callables follow the convention's Checked rules.

    Args:
        classes: The classes to check, each as a caller reaches it.
        owned: Which classes are the package's; only their definitions are checked.

    Raises:
        AssertionError: One block per callable the checker rejects, each starting
            ``<Class>.<name>:``, ``<Class>`` being the class checked, then the checker's
            message.
    """
    failures: list[str] = []
    for cls in classes:
        for name in handed_over(cls, owned=owned):
            try:
                assert_follows_convention(getattr(cls, name))
            except AssertionError as exc:
                failures.append(f"{cls.__name__}.{name}: {exc}")
    if failures:
        raise AssertionError("\n".join(failures))


def assert_parity(sync_cls: type, async_cls: type) -> None:
    """Assert that the two clients have the same methods with the same parameters.

    Args:
        sync_cls: The ``Client`` class.
        async_cls: The ``AsyncClient`` class.

    Raises:
        AssertionError: Headed ``<sync> and <async> differ:``, then one line per difference,
            starting with the method's name: a method one client lacks, naming it; a
            parameter differing, naming it; a method whose coroutine-ness is wrong.
    """
    sides = (sync_cls, async_cls)
    lines = list(_parameter_differences(sides, "__init__", exempt="http_client"))
    sync_methods, async_methods = (_public_methods(cls) for cls in sides)
    for name in sorted(sync_methods | async_methods):
        if name not in async_methods:
            lines.append(f"{name}: missing from {async_cls.__name__}")
        elif name not in sync_methods:
            lines.append(f"{name}: missing from {sync_cls.__name__}")
        else:
            lines.extend(_parameter_differences(sides, name))
        if name in sync_methods and inspect.iscoroutinefunction(getattr(sync_cls, name)):
            lines.append(f"{name}: {sync_cls.__name__}.{name} is a coroutine function")
        if name in async_methods and not inspect.iscoroutinefunction(getattr(async_cls, name)):
            lines.append(f"{name}: {async_cls.__name__}.{name} is not a coroutine function")
    if lines:
        header = f"{sync_cls.__name__} and {async_cls.__name__} differ:"
        raise AssertionError("\n".join([header, *lines]))


def _public_methods(cls: type) -> set[str]:
    return set(handed_over(cls, owned=_anything_but_object)) - {"__init__"}


def _parameters(cls: type, name: str) -> list[inspect.Parameter]:
    """The parameters a caller passes to ``cls.<name>``: its receiver dropped."""
    parameters = list(inspect.signature(getattr(cls, name), eval_str=True).parameters.values())
    # A classmethod arrives bound, without ``cls``; a staticmethod has no receiver.
    if isinstance(inspect.getattr_static(cls, name), staticmethod | classmethod):
        return parameters
    return parameters[1:]


def _parameter_differences(
    sides: tuple[type, type], name: str, *, exempt: str | None = None
) -> Iterator[str]:
    """One line per parameter of method ``name`` that differs between the two sides.

    ``exempt`` names a parameter whose annotation may differ.
    """
    names = (sides[0].__name__, sides[1].__name__)
    try:
        sync_parameters, async_parameters = (_parameters(cls, name) for cls in sides)
    except NameError as exc:
        yield f"{name}: an annotation does not resolve: {exc}"
        return
    for index in range(max(len(sync_parameters), len(async_parameters))):
        pair = [
            parameters[index] if index < len(parameters) else None
            for parameters in (sync_parameters, async_parameters)
        ]
        sync_parameter, async_parameter = pair
        if sync_parameter is None or async_parameter is None:
            yield _position_line(name, index, pair, names)
            continue
        if sync_parameter.name != async_parameter.name:
            yield _position_line(name, index, pair, names)
            continue
        for field in ("kind", "default", "annotation"):
            if field == "annotation" and sync_parameter.name == exempt:
                continue
            sync_value, async_value = (
                getattr(parameter, field) for parameter in (sync_parameter, async_parameter)
            )
            if sync_value != async_value:
                yield (
                    f"{name}: parameter {sync_parameter.name!r}: {field} "
                    f"{_spell(field, sync_value)} on {names[0]}, "
                    f"{_spell(field, async_value)} on {names[1]}"
                )


def _position_line(
    name: str, index: int, pair: list[inspect.Parameter | None], names: tuple[str, str]
) -> str:
    spelled = [repr(parameter.name) if parameter else "none" for parameter in pair]
    return f"{name}: parameter {index + 1}: {spelled[0]} on {names[0]}, {spelled[1]} on {names[1]}"


_KIND = type(inspect.Parameter.KEYWORD_ONLY)


def _spell(field: str, value: object) -> str:
    if value is inspect.Parameter.empty:
        return f"no {field}"
    if isinstance(value, _KIND):
        return value.description
    if field == "annotation":
        return inspect.formatannotation(value)
    return repr(value)
