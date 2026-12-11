"""Where a safeguard mutation's weakened function replaces the original, and what still keeps it.

:meth:`Replacements.replace` puts the weakened function wherever a loaded test module, or a class
one binds, holds the original, and the :func:`replacements` fixture puts each back once the test
ends. :func:`held_out_of_reach` then asks the garbage collector what still leads from a module of
the tool to the original. ``test_final_gate_safeguard_mutations.py`` runs both for each row, and
:func:`drop_unloaded_submodules` after each in-process run of a row's tests.
"""

import gc
import sys
import weakref
from collections.abc import Iterator
from types import FrameType, FunctionType, ModuleType
from typing import NamedTuple

import pytest

from tests.integration import final_gate

TOOL = final_gate.__name__
"""The final-gate tool's package: :func:`held_out_of_reach` reports names only in its modules."""

TESTS = "tests"
"""The package of the tests: :func:`drop_unloaded_submodules` unbinds its modules a run
dropped, and :meth:`Replacements.replace` replaces only in its modules.

The replacement leaves out the package itself, while the unbinding and the climb's stop at
classes and functions outside the tests count it. Either way gives the same result: the package
binds only its subpackages and defines no class or function."""


def loaded_test_modules() -> list[ModuleType]:
    """Every loaded module of the tests but this one: the tool's, and the tests that use it.

    Leaving it out skips nothing: neither it nor a class it binds holds a function of the tool.
    """
    return [
        module
        for name, module in list(sys.modules.items())
        if name.startswith(f"{TESTS}.") and name != __name__
    ]


class Replaced(NamedTuple):
    """An attribute :meth:`Replacements.replace` replaced, and the value to put back.

    A type of its own, so :func:`held_out_of_reach` stops at the record (:data:`CLIMB_STOPS`)
    rather than climbing on through the list that keeps it, as it would through a monkeypatch's.
    """

    space: object
    attribute: str
    value: object


class Replacements:
    """The attributes one test replaced, each put back by :meth:`put_back`."""

    def __init__(self) -> None:
        """Start with nothing replaced."""
        self._replaced: list[Replaced] = []

    def replace(self, original: object, function: object) -> int:
        """Put ``function`` wherever a loaded test module, or a class one binds, holds ``original``.

        Give how many attributes it replaced.
        """
        count = 0
        # A unit test imports the function it calls by name, so its module holds it too.
        for module in loaded_test_modules():
            spaces = [
                module,
                *(value for value in vars(module).values() if isinstance(value, type)),
            ]
            for space in spaces:
                for attribute, value in list(vars(space).items()):
                    if value is original:
                        setattr(space, attribute, function)
                        # Recorded once set: a space that refused keeps its value, and putting
                        # it back would only raise again.
                        self._replaced.append(Replaced(space, attribute, value))
                        count += 1
        return count

    def put_back(self) -> None:
        """Put back each attribute replaced, the last first, and raise what any put-back raised.

        A put-back that raises doesn't stop the others.
        """
        refused: list[Exception] = []
        for slot in reversed(self._replaced):
            try:
                setattr(slot.space, slot.attribute, slot.value)
            except Exception as error:
                refused.append(error)
        self._replaced.clear()
        if refused:
            raise ExceptionGroup("an attribute could not be put back", refused)


@pytest.fixture
def replacements() -> Iterator[Replacements]:
    """What one test replaces, put back once it ends.

    It is put back at teardown, as a monkeypatch puts back its own, so a row that fails still
    leaves the original in place for the next.
    """
    replacements = Replacements()
    yield replacements
    replacements.put_back()


CLIMB_STOPS = (
    FrameType,
    Replaced,
    pytest.MonkeyPatch,
    pytest.Config,
    pytest.Item,
    pytest.Collector,
    pytest.FixtureDef,
    pytest.FixtureRequest,
    pytest.CallInfo,
    pytest.TestReport,
    pytest.CollectReport,
    pytest.PytestPluginManager,
    pytest.HookRecorder,
    pytest.RecordedHookCall,
)
"""What :func:`held_out_of_reach` doesn't climb: no killer calls what these keep.

A frame keeps the function and locals of a call that ended or still runs, a raised exception's
traceback among them; a suspended generator keeps its own and is climbed as itself. A record of
:meth:`Replacements.replace` or a monkeypatch keeps the original to put back.

A session's config, plugin manager, nodes, fixtures, requests, calls and reports, and an earlier
in-process run's recorder and the hook calls it recorded, keep what that session collected and
built, the values it parametrized tests with included; the killers run in a session of their
own, which collects and builds its own. They decide no row's outcome: they keep the climb out of
the outer session's objects, which it would otherwise scan for every row.
"""


def held_out_of_reach(original: object) -> list[str]:
    """Each name in a module of the tool that still reaches ``original`` once it is replaced.

    Call it after :meth:`Replacements.replace`. It follows the references the garbage collector
    tracks back from ``original``, from each function ``original`` wraps, and from each weak
    reference to them, up to the namespaces of the loaded modules, and gives the names in the
    modules of :data:`TOOL` that lead to them. Those are the paths the live tool can take to
    ``original`` that the replacement didn't reach.

    A name in any other module is not a holder: the live tool doesn't run through it. The library,
    ``typing``, pytest and the tests keep functions in registries and caches of their own, and
    keep what the killer modules of an earlier in-process run left behind. The killers' own path
    needs no check: a row passes only when they fail.

    It doesn't climb on from:

    - a loaded module's namespace: it ends the path there;
    - a class or function defined outside the tests, whose ``__module__`` names no module of
      :data:`TESTS`: the library's, ``typing``'s, the standard library's or pytest's. Each is
      shared by everything built with it, the tool's objects included, so climbing on from one
      reaches every object of its kind: from a cache in a method of ``typing``'s special forms
      to each of the tool's annotations that uses one;
    - an object of a type in :data:`CLIMB_STOPS`.

    It can't see:

    - a value set in a ``ContextVar``: it sits in the thread's context, which no module binds
      and the collector doesn't track;
    - an object a module reaches only by a weak reference, its strong holders being behind a
      stop: weak references are followed only from the original and the functions it wraps, as
      following them from each object climbed would climb the weak caches ``abc`` keeps of each
      class checked against an ABC;
    - a function whose code holds the original among its constants: the compiler puts only
      literals and code there, so only a ``code.replace`` can, and code objects are untracked;
    - a class or function the tool defines or binds whose ``__module__`` names a module outside
      the tests, such as a wrapper a library's decorator made without ``functools.wraps``.

    It assumes that the modules outside :data:`TOOL` the tool imports keep none of its
    functions, and that no module of the tool keeps a registry or cache a test adds to: one
    would be reported for an object a killer left there, which the live tool never puts there.
    """
    namespaces = {
        id(vars(module)): module
        for module in list(sys.modules.values())
        if isinstance(module, ModuleType)
    }
    climb = _Climb(_climbed_from(original))
    holders: list[str] = []
    while climb.level:
        for referrer in climb.referrers():
            module = namespaces.get(id(referrer))
            if module is None:
                climb.see(referrer)
            elif module.__name__ == TOOL or module.__name__.startswith(f"{TOOL}."):
                holders += [
                    f"{module.__name__}.{name}"
                    for name, value in vars(module).items()
                    if id(value) in climb.level_ids
                ]
        climb.rise()
    return sorted(holders)


class _Climb:
    """The level :func:`held_out_of_reach` climbs from, the next level, and what it has seen.

    Each container the climb makes refers to what it climbs, so it would be among those objects'
    referrers: its id counts as seen before the next scan. ``_seen`` keeps each object seen alive
    until the climb ends, so no object made meanwhile can take the id of one seen; an object seen
    once isn't seen again.

    Each level takes :meth:`referrers`, then :meth:`see` for each referrer that isn't a loaded
    module's namespace, then :meth:`rise`. :func:`held_out_of_reach` keeps that order, and nothing
    checks it.
    """

    def __init__(self, start: tuple[object, ...]) -> None:
        """Start the climb at ``start``."""
        self.level = start
        self.level_ids = {id(found) for found in start}
        self._next: list[object] = []
        self._seen: list[object] = [*start]
        self._seen_ids = {id(self._seen), id(self._next), *self.level_ids}

    def referrers(self) -> list[object]:
        """Each object referring to one of the level that the climb hasn't seen or made."""
        # A call given an exact tuple as ``*args`` receives that tuple, so the level is among
        # its own referrers.
        self._seen_ids.add(id(self.level))
        found = gc.get_referrers(*self.level)
        self._seen_ids.add(id(found))
        unseen = [referrer for referrer in found if id(referrer) not in self._seen_ids]
        self._seen_ids.add(id(unseen))
        return unseen

    def see(self, referrer: object) -> None:
        """Count ``referrer`` as seen, and climb from it next if :meth:`_climbs_on` says to."""
        self._seen_ids.add(id(referrer))
        self._seen.append(referrer)
        if self._climbs_on(referrer):
            self._next.append(referrer)

    @staticmethod
    def _climbs_on(referrer: object) -> bool:
        """Whether to climb on from ``referrer``, which is not a loaded module's namespace.

        :func:`held_out_of_reach` lists where it doesn't, and why.
        """
        if isinstance(referrer, CLIMB_STOPS):
            return False
        if isinstance(referrer, type | FunctionType):
            return str(referrer.__module__).partition(".")[0] == TESTS
        return True

    def rise(self) -> None:
        """Make the referrers seen to be climbed the next level."""
        self.level = tuple(self._next)
        self.level_ids = {id(found) for found in self.level}
        self._next.clear()


def _climbed_from(original: object) -> tuple[object, ...]:
    """``original``, each function it wraps, and each weak reference to any of them."""
    wrapped = (original, *_wrapped(original))
    return (*wrapped, *(ref for each in wrapped for ref in weakref.getweakrefs(each)))


def _wrapped(wrapper: object) -> list[object]:
    """Each function ``wrapper`` wraps: its ``__wrapped__``, or a property's accessors."""
    if isinstance(wrapper, property):
        inner = [wrapper.fget, wrapper.fset, wrapper.fdel]
    else:
        inner = [getattr(wrapper, "__wrapped__", None)]
    return [found for each in inner if each is not None for found in (each, *_wrapped(each))]


def drop_unloaded_submodules() -> None:
    """Unbind from its package each test module a run imported that ``sys.modules`` no longer holds.

    A dropped module's loader keeps the whole run alive, which each search of
    :func:`held_out_of_reach` would otherwise climb through.
    """
    for name, module in list(sys.modules.items()):
        if name.partition(".")[0] != TESTS:
            continue
        for attribute, value in list(vars(module).items()):
            unloaded = isinstance(value, ModuleType) and value.__name__ not in sys.modules
            if unloaded and value.__name__ == f"{name}.{attribute}":
                delattr(module, attribute)
