"""Tell a breaking signature change from an allowed one, and give the check's verdict.

Surfaces compare by name: exports by export name, client methods by client and method name,
and the constructors of ``UnknownSymbol``, ``NoPrice`` and ``UnknownContract``
(``CALLER_BUILT``), which callers build for test doubles, by export name. Model fields, other
class attributes, the other methods of exported classes and the other exported classes'
constructors, which are private, aren't read. A change breaks when an existing caller could
fail on it.
Allowed: a new export, model class or client method; a new parameter with a default that is
keyword-only, or positional placed after every positional parameter the release has that is
still positional; a default added to a required parameter; a keyword-only parameter made
positional-or-keyword, placed the same way. Annotations and the order of keyword-only
parameters are never compared. Every other difference breaks, a client method made a coroutine
(``async``) or no longer one included, and a positional-only parameter made
positional-or-keyword too. That last breaks a caller only when the callable also takes
``**kwargs`` and the caller passes that name as a keyword; the rule reports it either way. An
added ``*args`` or ``**kwargs`` breaks no caller either, and is reported on purpose: the rule
stays strict, so a variadic added to the public API takes a new major.
"""

from collections.abc import Iterator
from dataclasses import dataclass

from tests.signature_check.records import (
    CALLER_BUILT,
    ClientMethod,
    Export,
    Param,
    Signature,
    Surface,
)
from tests.signature_check.versions import Version, read_version

_POSITIONAL = ("positional-only", "positional-or-keyword")
_VARIADIC = ("var-positional", "var-keyword")
FAILED = "signature check failed: "


@dataclass(frozen=True)
class Release:
    """The last release: its tag, the tag's version and the tagged source's surface."""

    tag: str
    version: Version
    surface: Surface


@dataclass(frozen=True)
class Verdict:
    """Whether the check passes, and the lines it prints."""

    passed: bool
    lines: tuple[str, ...]


def invalid_version(declared: str) -> str:
    """The failure line for a declared ``__version__`` that is no version."""
    return f"{FAILED}__version__ {declared!r} is neither a PEP 440 nor a SemVer version"


def judge(release: Release, current: Surface) -> Verdict:
    """The verdict on the current surface against the last release.

    Args:
        release: The last release.
        current: The surface being checked; its ``version`` is the declared ``__version__``.

    Returns:
        A failure for an invalid declared version; a pass for a new major; a pass when
        nothing breaks; else a failure naming every breaking change, each with the tag, the
        declared version and both fixes.
    """
    declared = read_version(current.version)
    if declared is None:
        return Verdict(passed=False, lines=(invalid_version(current.version),))
    if declared.major > release.version.major:
        return Verdict(
            passed=True,
            lines=(
                f"signature check: __version__ {current.version} is a new major after "
                f"{release.tag}, so signatures may change",
            ),
        )
    changes = breaking_changes(release.surface, current)
    if not changes:
        return Verdict(
            passed=True,
            lines=(
                f"signature check: no breaking signature change against {release.tag} "
                f"(__version__ {current.version})",
            ),
        )
    fixes = (
        f"against {release.tag}, __version__ {current.version}: restore the signature, "
        f"or set __version__ to {release.version.next_major()}"
    )
    header = (
        f"{FAILED}{len(changes)} breaking change(s) against {release.tag}, "
        f"and __version__ {current.version} is not a new major:"
    )
    return Verdict(passed=False, lines=(header, *(f"  {change} ({fixes})" for change in changes)))


def breaking_changes(release: Surface, current: Surface) -> list[str]:
    """Every breaking change from ``release`` to ``current``, in release order."""
    return [
        *_export_changes(release.exports, current.exports),
        *_callable_changes(release.methods, current.methods),
        *_constructor_changes(release, current),
    ]


def _export_changes(release: tuple[Export, ...], current: tuple[Export, ...]) -> Iterator[str]:
    kinds = {export.name: export.kind for export in current}
    for export in release:
        if export.name not in kinds:
            yield f"export {export.name} ({export.kind}) removed"
        elif kinds[export.name] != export.kind:
            yield f"export {export.name}: kind changed from {export.kind} to {kinds[export.name]}"


def _callable_changes(
    release: tuple[ClientMethod, ...], current: tuple[ClientMethod, ...]
) -> Iterator[str]:
    methods = {method.label: method for method in current}
    for method in release:
        if method.label not in methods:
            yield f"{method.label} removed"
            continue
        now = methods[method.label]
        if method.coroutine != now.coroutine:
            change = "made a coroutine" if now.coroutine else "no longer a coroutine"
            yield f"{method.label}: {change}"
        yield from _Comparison(method, now).changes()


def _constructor_changes(release: Surface, current: Surface) -> Iterator[str]:
    # A constructor is compared only where both sides export the caller-built class, whatever
    # its kind: a kind change is already named apart.
    names = [[e.name for e in surface.exports] for surface in (release, current)]
    compared = [name for name in names[0] if name in CALLER_BUILT and name in names[1]]
    released = {c.owner: c for c in release.constructors if c.owner in compared}
    present = {c.owner: c for c in current.constructors if c.owner in compared}
    for name in compared:
        if name in released and name in present:
            yield from _Comparison(released[name], present[name]).changes()
        elif name in released:
            yield f"{name}.__init__: the release defines a constructor, the current package doesn't"
        elif name in present:
            yield f"{name}.__init__: the current package defines a constructor, the release doesn't"


class _Comparison:
    """One callable's parameters, the release's against the current ones."""

    def __init__(self, release: Signature, current: Signature) -> None:
        self.label = release.label
        self.release = release
        self.current = current
        self.before = {param.name: param for param in release.parameters}
        self.order = [param.name for param in current.parameters]
        # Positional parameters the release has that are still positional, in current order:
        # a new or relaxed positional parameter placed before one of them shifts it.
        self.kept = [
            p.name
            for p in current.parameters
            if p.kind in _POSITIONAL
            and p.name in self.before
            and self.before[p.name].kind in _POSITIONAL
        ]
        # A parameter a new or relaxed one shifts is named once, as shifted, not as reordered.
        self.shifted = {
            name
            for param in current.parameters
            if self._enters_positional(param)
            for name in self._shifts(param)
        }

    def changes(self) -> Iterator[str]:
        after = set(self.order)
        for param in self.release.parameters:
            if param.name not in after:
                yield f"{self.label}: parameter {_spelled(param)} removed"
        for param in self.current.parameters:
            old = self.before.get(param.name)
            yield from self._added(param) if old is None else self._kept(old, param)
        yield from self._reordered()

    def _added(self, param: Param) -> Iterator[str]:
        if param.kind in _VARIADIC:
            yield f"{self.label}: parameter {_spelled(param)} ({param.kind}) added"
        elif param.default is None:
            yield f"{self.label}: parameter {param.name} ({param.kind}) added without a default"
        elif self._enters_positional(param) and (shifted := self._shifts(param)):
            yield (
                f"{self.label}: parameter {param.name} added before positional parameter(s) "
                f"{', '.join(shifted)}, which it shifts"
            )

    def _kept(self, old: Param, new: Param) -> Iterator[str]:
        relaxed = self._enters_positional(new)
        if relaxed and (shifted := self._shifts(new)):
            yield (
                f"{self.label}: parameter {new.name} made positional-or-keyword before "
                f"positional parameter(s) {', '.join(shifted)}, which it shifts"
            )
        elif old.kind != new.kind and not relaxed:
            yield f"{self.label}: parameter {new.name}: kind changed from {old.kind} to {new.kind}"
        if old.default is not None and old.default != new.default:
            now = "no default" if new.default is None else new.default
            yield f"{self.label}: parameter {new.name}: default changed from {old.default} to {now}"

    def _enters_positional(self, param: Param) -> bool:
        # A new positional parameter with a default, or a keyword-only one made
        # positional-or-keyword.
        old = self.before.get(param.name)
        if old is None:
            return param.kind in _POSITIONAL and param.default is not None
        return old.kind == "keyword-only" and param.kind == "positional-or-keyword"

    def _shifts(self, param: Param) -> list[str]:
        index = self.order.index(param.name)
        return [name for name in self.kept if self.order.index(name) > index]

    def _reordered(self) -> Iterator[str]:
        # Ranks among the parameters positional on both sides: an index change caused by an
        # insertion, a removal or a kind change keeps them, and is named with that change.
        kept = set(self.kept)
        old_order = [p.name for p in self.release.parameters if p.name in kept]
        moved = [
            name
            for rank, name in enumerate(self.kept)
            if name not in self.shifted and old_order.index(name) != rank
        ]
        if moved:
            yield f"{self.label}: positional parameters reordered: {', '.join(moved)}"


def _spelled(param: Param) -> str:
    stars = {"var-positional": "*", "var-keyword": "**"}.get(param.kind, "")
    return f"{stars}{param.name}"
