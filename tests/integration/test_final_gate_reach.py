"""The reach check of the safeguard mutation suite: what it finds, and what it puts back."""

import functools
import sys
import textwrap
import weakref
from collections.abc import Callable, Iterator
from types import FunctionType, ModuleType
from typing import ClassVar

import pytest

from greenrobin_stocks._models.base import Model, build, converted_field
from tests.integration import final_gate_reach
from tests.integration.final_gate import command
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate_reach import (
    TESTS,
    TOOL,
    Replacements,
    drop_unloaded_submodules,
    held_out_of_reach,
)

pytestmark = pytest.mark.unit

PROBE = f"{TOOL}.held_out_of_reach_probe"


def out_of_reach(
    original: object,
    monkeypatch: pytest.MonkeyPatch,
    replacements: Replacements,
    /,
    **bound: object,
) -> list[str]:
    """Bind ``bound`` in a module of the tool, replace ``original``, and give what still keeps it."""
    probe = ModuleType(PROBE)
    vars(probe).update(bound)
    monkeypatch.setitem(sys.modules, PROBE, probe)
    replacements.replace(original, object())
    return held_out_of_reach(original)


def probe_holders(*names: str) -> list[str]:
    """The holders ``names`` of the probe module, as :func:`held_out_of_reach` gives them."""
    return sorted(f"{PROBE}.{name}" for name in names)


def test_a_function_kept_in_a_default_or_a_container_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    def by_default(found: object = original) -> object:
        return found

    table = {"key": [original]}

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        named=original,
        by_default=by_default,
        in_a_table={"key": (original,)},
        deep_path_first=([table], table),
    )

    assert kept == probe_holders("by_default", "deep_path_first", "in_a_table")


def test_a_method_is_out_of_reach_only_through_what_it_keeps_not_through_its_class(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Annotated:
        # On Python 3.14 a class body's annotation gives the class a function that keeps the
        # class's namespace, each method among them, to evaluate it.
        note: str

        def replaced(self) -> None:
            """A method :meth:`Replacements.replace` replaces on the class."""

        def keeping(self, found: object = original) -> object:
            return found

    method = out_of_reach(
        vars(Annotated)["replaced"], monkeypatch, replacements, Annotated=Annotated
    )
    default = out_of_reach(original, monkeypatch, replacements, Annotated=Annotated)

    assert method == []
    assert default == probe_holders("Annotated")


def test_a_slot_the_replacement_reaches_is_not_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def getter(self: object) -> None:
        """A getter only a property keeps."""

    def plain() -> None:
        """A function a class binds."""

    def function() -> None:
        """A function a staticmethod keeps."""

    def method(cls: type[object]) -> None:
        """A function a classmethod keeps."""

    shown = property(getter)
    made = staticmethod(function)
    built = classmethod(method)

    class First:
        attribute = plain
        made_here = made
        shown_here = shown
        built_here = built

    class Second:
        made_too = made
        shown_too = shown
        built_too = built

    class Outer:
        class Inner:
            """A nested class a module binds too, so the replacement reaches it."""

            made_inside = made

    bound = {"First": First, "Second": Second, "Outer": Outer, "Inner": Outer.Inner}
    kept = [
        out_of_reach(slot, monkeypatch, replacements, **bound)
        for slot in (plain, shown, made, built)
    ]

    assert kept == [[], [], [], []]


def test_a_function_kept_in_a_container_on_a_class_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class InADict:
        table: ClassVar = {"key": original}

    class InATuple:
        row = (original,)

    class Nested:
        rows: ClassVar = [{"key": (original,)}]

    kept = out_of_reach(
        original, monkeypatch, replacements, InADict=InADict, InATuple=InATuple, Nested=Nested
    )

    assert kept == probe_holders("InADict", "InATuple", "Nested")


def test_a_function_a_nested_class_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Outer:
        class Inner:
            own = original
            outer: ClassVar[type | None] = None

    class Bound:
        class Inner:
            """A nested class a module binds too, so the replacement reaches it."""

            own = original

    def keeping(self: object, found: object = original) -> object:
        return found

    class TwoDeep:
        class Mid:
            class Inner:
                table: ClassVar = {"key": [original]}

    class WrappedInside:
        class Inner:
            @staticmethod
            def made(found: object = original) -> object:
                return found

            shown = property(keeping)

    class Inside:
        table: ClassVar = {"key": original}

    class DeepPathFirst:
        rows = ([Inside],)
        inside = Inside

    Outer.Inner.outer = Outer
    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        Outer=Outer,
        Bound=Bound,
        BoundInner=Bound.Inner,
        TwoDeep=TwoDeep,
        WrappedInside=WrappedInside,
        DeepPathFirst=DeepPathFirst,
    )

    assert kept == probe_holders("DeepPathFirst", "Outer", "TwoDeep", "WrappedInside")


def test_a_function_a_wrapped_method_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    def keeping(self: object, found: object = original) -> None:
        """Keep ``found`` in a default, as a getter, a setter, a deleter or a method."""

    class ByStaticmethod:
        @staticmethod
        def made(*, found: object = original) -> object:
            return found

    class ByClassmethod:
        @classmethod
        def made(cls) -> object:
            return original

    class ByGetter:
        shown = property(keeping)

    class BySetter:
        shown = property(None, keeping)

    class ByDeleter:
        shown = property(None, None, keeping)

    class ByCachedProperty:
        shown = functools.cached_property(keeping)

    class ByPartialmethod:
        made = functools.partialmethod(keeping)

    class ByCache:
        @staticmethod
        @functools.cache
        def made(found: object = original) -> object:
            return found

    class Wrapping:
        made = staticmethod(original)

    class Meta(type):
        registry: ClassVar = {"key": original}

    class ByMetaclass(metaclass=Meta):
        """A class whose metaclass no module binds."""

    classes = [
        ByStaticmethod,
        ByClassmethod,
        ByGetter,
        BySetter,
        ByDeleter,
        ByCachedProperty,
        ByPartialmethod,
        ByCache,
        Wrapping,
        ByMetaclass,
    ]
    kept = out_of_reach(
        original, monkeypatch, replacements, **{wrapped.__name__: wrapped for wrapped in classes}
    )

    assert kept == probe_holders(*(wrapped.__name__ for wrapped in classes))


def test_a_function_an_instance_a_method_a_generator_or_a_mark_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original(self: object) -> None:
        """The method a row weakens."""

    class Method:
        made = original

    class Keeping:
        def __init__(self) -> None:
            self.kept = original

    def suspended(found: object = original) -> Iterator[object]:
        yield found

    running = suspended()
    next(running)

    @pytest.mark.parametrize("found", [original])
    def marked(found: object) -> None:
        """A function its mark gives the original to, as pytest would."""

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        Method=Method,
        bound_method=Method().made,
        instance=Keeping(),
        generator=running,
        marked=marked,
    )

    assert kept == probe_holders("bound_method", "generator", "instance", "marked")


def test_the_function_a_replaced_wrapper_keeps_is_found_out_of_reach_where_bound_alone(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def made() -> None:
        """A function a staticmethod keeps."""

    def getter(self: object) -> None:
        """A getter a property keeps."""

    def setter(self: object, value: object) -> None:
        """A setter a property keeps, with no getter."""

    def deleter(self: object) -> None:
        """A deleter a property keeps, with no getter."""

    def inner() -> None:
        """A function two wrappers deep."""

    @functools.wraps(inner)
    def middle() -> None:
        """A wrapper of ``inner``."""

    @functools.wraps(middle)
    def outer() -> None:
        """A wrapper of ``middle``."""

    class Wrapping:
        usable = staticmethod(made)
        shown = property(getter)
        set_only = property(None, setter)
        delete_only = property(None, None, deleter)
        twice = outer

    kept = [
        out_of_reach(
            vars(Wrapping)[slot], monkeypatch, replacements, Wrapping=Wrapping, alone=alone
        )
        for slot, alone in (
            ("usable", made),
            ("shown", getter),
            ("set_only", setter),
            ("delete_only", deleter),
            ("twice", inner),
        )
    ]

    assert kept == [probe_holders("alone")] * 5


def test_a_function_a_weak_reference_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        referenced=weakref.ref(original),
        by_key=weakref.WeakValueDictionary({"key": original}),
    )

    assert kept == probe_holders("by_key", "referenced")


def test_a_function_a_dict_or_class_with_a_spec_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Specified:
        """A class whose namespace holds a ``__spec__``, as a module's does."""

        __spec__ = None
        table: ClassVar = {"key": original}

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        Specified=Specified,
        copied={"__spec__": None, "named": original},
    )

    assert kept == probe_holders("Specified", "copied")


def cached(found: object) -> Callable[[str], object]:
    """A cache that gave ``found`` once, so only the cache keeps it."""
    pending = [found]

    @functools.lru_cache(maxsize=8)
    def handler(key: str) -> object:
        return pending.pop()

    handler("key")
    return handler


def test_a_function_a_registry_or_cache_of_the_tool_keeps_is_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        handlers=[original],
        table={"key": original},
        caches={"key": cached(original)},
    )

    assert kept == probe_holders("caches", "handlers", "table")


def test_a_function_is_found_out_of_reach_only_where_a_module_of_the_tool_keeps_it(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    def by_default(found: object = original) -> object:
        return found

    class Keeping:
        table: ClassVar = {"key": original}

    holders = {
        "by_default": by_default,
        "Keeping": Keeping,
        "handlers": [original],
        "caches": {"key": cached(original)},
    }
    # A test module the replacement reaches, and a library module it doesn't.
    for name in (f"{TESTS}.held_out_of_reach_test", "greenrobin_stocks.held_out_of_reach_library"):
        outside = ModuleType(name)
        vars(outside).update(holders)
        monkeypatch.setitem(sys.modules, name, outside)

    kept = out_of_reach(original, monkeypatch, replacements, **holders)

    assert kept == probe_holders(*holders)


LIBRARY = """
import functools


class Form:
    @functools.cache
    def __getitem__(self, item):
        return item


FORM = Form()
"""
"""A library's form that caches what it was subscripted with, as ``typing``'s special forms do."""


def test_a_function_a_library_caches_is_not_found_out_of_reach_through_what_the_tool_binds(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Keeping:
        check = staticmethod(original)

    library = ModuleType("greenrobin_stocks.held_out_of_reach_library")
    exec(LIBRARY, vars(library))  # noqa: S102 -- this module's own source text
    monkeypatch.setitem(sys.modules, library.__name__, library)
    # Subscripted as a killer subscripts ``Optional`` with its own class.
    vars(library)["FORM"][Keeping]

    # The tool binds the form, as a module of it binds ``typing.Union`` by importing it.
    assert out_of_reach(original, monkeypatch, replacements, form=vars(library)["FORM"]) == []


def test_a_model_a_test_defines_in_its_body_is_not_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original(value: str | None) -> str:
        """The function a row weakens, shaped as a field's conversion."""
        return value or ""

    def run_killer() -> None:
        """Define and use the models a killer test might, which the library's registry keeps."""

        class Placed(Model):
            id: str | None = converted_field(original, "an id")

        class Reply(Model):
            check = staticmethod(original)

        assert build(Placed, {"id": "abc"}).id == "abc"
        assert Reply.check("abc") == "abc"

    run_killer()

    assert out_of_reach(original, monkeypatch, replacements) == []


def test_a_function_only_a_traceback_or_a_replacement_record_keeps_is_not_found_out_of_reach(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    def raising(found: object) -> None:
        """Raise, leaving ``found`` among the locals of a frame on the traceback."""
        raise ValueError(type(found).__name__)

    with pytest.raises(ValueError, match="function") as caught:
        raising(original)

    kept = out_of_reach(
        original,
        monkeypatch,
        replacements,
        raised=caught.value,
        named=original,
        records=replacements,
    )

    assert kept == []


def test_a_function_only_a_pytest_object_keeps_is_not_found_out_of_reach(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    plugins = pytest.PytestPluginManager()
    patching = pytest.MonkeyPatch()
    fixture = pytest.FixtureDef(
        request.config, None, "kept", original, "function", None, node=request.node, _ispytest=True
    )
    recorder = pytest.HookRecorder(plugins, _ispytest=True)
    session = {
        "config": request.config,
        "item": request.node,
        "collector": request.session,
        "request": request,
        "plugins": plugins,
        "patching": patching,
        "fixture": fixture,
        "recorder": recorder,
    }
    for value in session.values():
        monkeypatch.setattr(value, "held_out_of_reach_kept", original, raising=False)
    made: dict[str, object] = {
        "call": pytest.CallInfo.from_call(lambda: original, "call"),
        "test_report": pytest.TestReport(
            "kept",
            ("kept", None, "kept"),
            {},
            "passed",
            None,
            "call",
            user_properties=[("kept", original)],
        ),
        "collect_report": pytest.CollectReport("kept", "passed", None, None, kept=original),
        "hook_call": pytest.RecordedHookCall("kept", {"kept": original}),
    }

    kept = out_of_reach(original, monkeypatch, replacements, **session, **made)
    recorder.finish_recording()

    assert kept == []


def run_row(pytester: pytest.Pytester, body: str) -> pytest.HookRecorder:
    """Run one test whose body is ``body``, given the ``replacements`` fixture and ``probe``.

    ``probe`` is the probe module, which the caller binds in ``sys.modules`` first.
    """
    pytester.makepyfile(
        test_row=textwrap.dedent(f"""
            import sys

            import pytest

            from {final_gate_reach.__name__} import replacements


            def test_row(replacements):
                probe = sys.modules["{PROBE}"]
            """)
        + textwrap.indent(textwrap.dedent(body), "    ")
    )
    return pytester.inline_run("-p", "no:cacheprovider")  # pyright: ignore[reportUnknownMemberType] -- pytest leaves inline_run's plugins parameter unannotated


def test_a_row_that_fails_puts_back_what_it_replaced(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    def original() -> None:
        """The function a row weakens."""

    probe = ModuleType(PROBE)
    vars(probe).update(named=original)
    monkeypatch.setitem(sys.modules, PROBE, probe)

    recorder = run_row(
        pytester,
        """
        replacements.replace(probe.named, object())
        pytest.fail("a failing row")
        """,
    )

    recorder.assertoutcome(failed=1)
    assert vars(probe)["named"] is original


def test_a_space_that_refuses_the_replacement_leaves_the_others_put_back(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Refusing(type):
        """A metaclass whose classes refuse each attribute set on them."""

        def __setattr__(cls, name: str, value: object) -> None:
            raise AttributeError(name)

    probe = ModuleType(PROBE)
    vars(probe).update(named=original, Refuses=Refusing("Refuses", (), {"held": original}))
    monkeypatch.setitem(sys.modules, PROBE, probe)

    recorder = run_row(pytester, "replacements.replace(probe.named, object())")

    recorder.assertoutcome(failed=1)
    assert vars(probe)["named"] is original


def test_a_space_that_refuses_the_original_back_leaves_the_others_put_back(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    def original() -> None:
        """The function a row weakens."""

    class Unrestorable(type):
        """A metaclass whose classes take a replacement but refuse the original back."""

        def __setattr__(cls, name: str, value: object) -> None:
            if value is original:
                raise AttributeError(name)
            super().__setattr__(name, value)

    probe = ModuleType(PROBE)
    vars(probe).update(named=original, Keeps=Unrestorable("Keeps", (), {"held": original}))
    monkeypatch.setitem(sys.modules, PROBE, probe)

    recorder = run_row(pytester, "assert replacements.replace(probe.named, object()) == 2")

    # The row passes, and its teardown fails on the class that refused.
    recorder.assertoutcome(passed=1, failed=1)
    assert vars(probe)["named"] is original


def test_a_slot_replaced_twice_is_put_back_to_its_first_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def original() -> None:
        """The function a row weakens."""

    def first() -> None:
        """The first replacement."""

    probe = ModuleType(PROBE)
    vars(probe).update(named=original)
    monkeypatch.setitem(sys.modules, PROBE, probe)
    replacements = Replacements()
    replacements.replace(original, first)
    replacements.replace(first, object())

    replacements.put_back()

    assert vars(probe)["named"] is original


def of_the_tool(value: object) -> bool:
    """Whether ``value`` is a function a module of the tool defines, or wraps one."""
    if isinstance(value, property):
        return any(of_the_tool(accessor) for accessor in (value.fget, value.fset, value.fdel))
    if isinstance(value, FunctionType) and (
        value.__module__ == TOOL or value.__module__.startswith(f"{TOOL}.")
    ):
        return True
    wrapped = getattr(value, "__wrapped__", None)
    return wrapped is not None and of_the_tool(wrapped)


def test_the_module_the_replacement_leaves_out_holds_no_function_of_the_tool() -> None:
    # ``loaded_test_modules`` leaves ``final_gate_reach`` out, so a function of the tool that it,
    # or a class it binds, held would never be replaced.
    spaces: list[ModuleType | type] = [
        final_gate_reach,
        *(value for value in vars(final_gate_reach).values() if isinstance(value, type)),
    ]
    controls = (command.launch, staticmethod(command.launch), vars(Gate)["stdin"])

    held = [
        f"{space.__name__}.{attribute}"
        for space in spaces
        for attribute, value in vars(space).items()
        if of_the_tool(value)
    ]

    assert all(of_the_tool(control) for control in controls)
    assert held == []


DROPPED = """
from typing import Annotated, Callable, ClassVar, Literal, Optional, overload

from greenrobin_stocks._models.base import Model, converted_field


class Seen:
    def describe(self) -> str:
        return "seen"


class Log:
    entries: ClassVar[list[Seen]] = []


HOOK = Callable[[Seen], None]
MAYBE = Optional[Seen]


class Fake:
    check = staticmethod(original)


FAKES = Optional[Fake]


class Reply(Model):
    check = staticmethod(original)
    checks: ClassVar = (original,)


class Placed(Model):
    id: Optional[str] = converted_field(original, "an id")


class Checked(Model):
    def checked(self) -> None:
        original()


@overload
def given(value: int) -> int: ...
@overload
def given(value: str) -> str: ...
def given(value):
    return original() or value


NAMED = Annotated[int, original]
PICKED = Literal[original]
"""
"""A killer module's helpers, which loaded modules outside the tool keep: ``typing``'s caches
keep its classes through the subscripts on every Python version and through the ``ClassVar``
annotation before 3.14, and the original through ``Annotated`` and ``Literal``; ``typing``'s
registry of overloads keeps the ``given`` stubs, and the library's registry of kinds each
``Model`` subclass and ``Placed``'s conversion. ``Seen``, ``Checked`` and ``given`` reach the
original through their globals, ``Fake`` and ``Reply`` in slots of their own."""


def test_a_dropped_module_is_found_out_of_reach_only_where_its_module_object_is_bound(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def original() -> None:
        """The function a row weakens."""

    # As a pytester run leaves a killer module it imported: out of ``sys.modules``, with the
    # original it imported by name in its namespace, and its objects in loaded modules' caches.
    dropped = ModuleType(f"{PROBE}_dropped")
    vars(dropped).update(original=original)
    exec(DROPPED, vars(dropped))  # noqa: S102 -- this module's own source text

    unbound = out_of_reach(original, monkeypatch, replacements)
    stale = out_of_reach(original, monkeypatch, replacements, stale=dropped)

    assert unbound == []
    assert stale == probe_holders("stale")


def test_a_function_wrapped_in_each_slot_of_a_class_is_found_out_of_reach_from_each(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    def function(owner: type[object], *found: object) -> None:
        """A function a class binds plainly and in a staticmethod, a property and a classmethod."""

    def wrapping() -> type:
        """A class of its own for each check, as a replaced slot stays replaced till teardown."""

        class Wrapping:
            plain = function
            made = staticmethod(function)
            shown = property(function)
            built = classmethod(function)

        return Wrapping

    kept = [
        out_of_reach(vars(fresh)[slot], monkeypatch, replacements, Wrapping=fresh)
        for slot in ("plain", "made", "shown", "built")
        for fresh in [wrapping()]
    ]

    assert kept == [probe_holders("Wrapping")] * 4


def test_a_run_unbinds_each_test_module_it_dropped_from_its_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = ModuleType(PROBE)
    dropped = ModuleType(f"{PROBE}.dropped")
    loaded = ModuleType(f"{PROBE}.loaded")
    other = ModuleType("held_out_of_reach_registry")
    vars(package).update(dropped=dropped, loaded=loaded, other=other)
    monkeypatch.setitem(sys.modules, PROBE, package)
    monkeypatch.setitem(sys.modules, loaded.__name__, loaded)

    drop_unloaded_submodules()

    assert {name: vars(package).get(name) for name in ("dropped", "loaded", "other")} == {
        "dropped": None,
        "loaded": loaded,
        "other": other,
    }
