"""The final-gate tool's section selection: which sections a run sends anything but reads in.

A run sends orders, transfers and account edits only in the sections its changes reach. The
changes are the paths that differ between a base commit and the working tree, committed or not
(``git diff --name-only --no-renames``, so a moved file counts at its old path and its new
one), and the untracked files under ``src/``. The base is the commit the local tag
:data:`PASSED_TAG` names, which a passing run moves to the commit it ran on; without the tag,
the nearest ``v*`` tag reachable from ``HEAD``; without either, every section runs. An
uncommitted edit counts, so a run covers the code it runs. :data:`SECTIONS_BY_PATH` maps each
path to the sections it reaches. A path under ``src/`` the table doesn't name reaches every
section. ``pyproject.toml`` and ``uv.lock`` reach every section only when their committed
content changed the dependencies: ``[project].dependencies``, or a version ``uv.lock`` locks
for them or theirs. An uncommitted edit to either reaches no section until it is committed;
the tag doesn't move while it is uncommitted, so the next run after the commit picks it up.
``--only`` replaces the choice. The read-only checks,
:attr:`GateSection.READS`, run whatever is chosen.

The tool never pushes the tag. It moves it only after a run that exits 0, ran every section
the changes chose and ran on a tree whose tracked files have no uncommitted edits, so a run
narrowed by ``--only``, or one that ran with an edit later discarded, leaves the next run's
base where it was. So does a run in which a step of a chosen section didn't run: skipped,
held or declined, outside its session or for want of what it needs, a transfer with no answer
that shows it was made, a step whose answer leaves its question open, or never reached because
its section ended early. Only the crypto steps the account's kind rules out don't count, since
an account takes one crypto path or the other.
"""

import subprocess
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Any, Final

from tests.integration.final_gate.steps import GateSection

PASSED_TAG: Final = "final-gate-passed"
RELEASE_TAG_PATTERN: Final = "v*"
PATHS_SHOWN: Final = 5
"""The most paths the confirmation screen names for one section."""

ORDER_SECTIONS: Final = frozenset(GateSection) - {GateSection.READS}
"""Every section a run chooses: each sends more than reads, an order, a transfer, the session's
refresh or a watchlist write."""

_NONE: Final[frozenset[GateSection]] = frozenset()
_STOCK: Final = frozenset({GateSection.STOCK_ORDERS})
_OPTION: Final = frozenset({GateSection.OPTION_ORDERS})
_API: Final = frozenset({GateSection.CRYPTO_TRADING_API})
_SRC: Final = "src/greenrobin_stocks/"
PYPROJECT: Final = "pyproject.toml"
UV_LOCK: Final = "uv.lock"
PROJECT: Final = "greenrobin-stocks"
"""The package's name in ``uv.lock``, whose locked dependencies the orders run on."""

SECTIONS_BY_PATH: Final[tuple[tuple[str, frozenset[GateSection]], ...]] = (
    # The package's version and re-exports change every release and send nothing themselves.
    (f"{_SRC}__init__.py", _NONE),
    (f"{_SRC}py.typed", _NONE),
    # Login, the request path, accounts and models, and the client's assembly: every order,
    # transfer and watchlist write goes through them, and the refresh check checks the login.
    (f"{_SRC}_clients.py", ORDER_SECTIONS),
    (f"{_SRC}_core/", ORDER_SECTIONS),
    (f"{_SRC}_sessions/", ORDER_SECTIONS),
    (f"{_SRC}_request/", ORDER_SECTIONS),
    (f"{_SRC}_accounts/", ORDER_SECTIONS),
    (f"{_SRC}_models/", ORDER_SECTIONS),
    # The checks on the numbers, days and times a caller passes, which orders and transfers
    # run before sending.
    (f"{_SRC}_inputs/", ORDER_SECTIONS),
    # The order machinery the stock, option, app crypto and official API orders share.
    (f"{_SRC}_orders/", _STOCK | _OPTION | frozenset({GateSection.CRYPTO}) | _API),
    (f"{_SRC}_stock_orders/", _STOCK),
    (f"{_SRC}_option_orders/", _OPTION),
    (f"{_SRC}_options/", _OPTION),
    # The quotes and market hours the stock and option orders are priced and timed by, and
    # the symbol check the official API's orders run.
    (f"{_SRC}_market_data/", _STOCK | _OPTION | _API),
    # The official API's orders check their increments and order ids with app crypto's code.
    (f"{_SRC}_crypto/", frozenset({GateSection.CRYPTO}) | _API),
    (f"{_SRC}_banking/", frozenset({GateSection.TRANSFERS})),
    (f"{_SRC}_futures/", frozenset({GateSection.PRODUCTS})),
    (f"{_SRC}_documents/_watchlists/", frozenset({GateSection.WATCHLISTS})),
    (f"{_SRC}_crypto_trading_api/", _API),
    # Areas the gate places nothing through.
    (f"{_SRC}_documents/", _NONE),
    (f"{_SRC}_order_export/", _NONE),
    (f"{_SRC}_ipo/", _NONE),
    (f"{_SRC}_streaming/", _NONE),
    # The gate's own code: what it sends, how it logs in, and how it words its lines.
    ("tests/integration/final_gate/", ORDER_SECTIONS),
    ("tests/integration/conftest.py", ORDER_SECTIONS),
    ("tests/integration/live_login.py", ORDER_SECTIONS),
    ("tests/integration/report.py", ORDER_SECTIONS),
    # The official API section loads the owner's keys with the live cases' loader.
    ("tests/integration/cases/crypto_trading_api.py", _API),
    ("tests/integration/gate_products/", frozenset({GateSection.PRODUCTS})),
)
"""Each path prefix and the sections a change under it reaches; a path ending in ``/`` is a
directory. The first entry that matches a path decides."""

Git = Callable[[Sequence[str]], str | None]
"""Runs ``git`` with the arguments in the checkout and returns its output, ``None`` when it
fails."""

_ROOT: Final = Path(__file__).resolve().parents[3]


def run_git(arguments: Sequence[str]) -> str | None:
    """Run ``git`` in the checkout the tool belongs to.

    Args:
        arguments: The arguments after ``git``.

    Returns:
        Its standard output, or ``None`` when it exits non-zero or ``git`` can't start.
    """
    try:
        done = subprocess.run(  # noqa: S603 -- git, with the tool's own fixed arguments
            ["git", *arguments],  # noqa: S607 -- the owner's git, as their shell finds it
            cwd=_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


@dataclass(frozen=True)
class Selection:
    """The sections a run sends anything but reads in, and why each was chosen.

    Attributes:
        base: How the changes were found, as the confirmation screen words it.
        chosen: Each section the run chooses, with why it was chosen: the changed paths
            that reach it, ``--only``, or why every section runs.
        head: The commit the run starts on, which a pass moves :data:`PASSED_TAG` to;
            ``None`` when git wasn't read.
        left_out: The sections the changes chose that ``--only`` left out.
    """

    base: str
    chosen: Mapping[GateSection, str]
    head: str | None = None
    left_out: frozenset[GateSection] = field(default_factory=frozenset[GateSection])

    @property
    def sections(self) -> frozenset[GateSection]:
        """The sections the run goes through: the chosen ones and the read-only checks."""
        return frozenset({*self.chosen, GateSection.READS})


def in_order(sections: Iterable[GateSection]) -> list[GateSection]:
    """List ``sections`` once each, in the order :class:`GateSection` declares them."""
    found = set(sections)
    return [section for section in GateSection if section in found]


def selecting(sections: Iterable[GateSection], why: str, *, base: str = "not read") -> Selection:
    """Choose ``sections`` for one reason, with no commit to record a pass on.

    Args:
        sections: The sections; :attr:`GateSection.READS` among them adds nothing.
        why: Why each was chosen.
        base: How the changes were found.

    Returns:
        The selection.
    """
    return Selection(
        base, {section: why for section in in_order(sections) if section in ORDER_SECTIONS}
    )


EVERY_SECTION: Final = selecting(ORDER_SECTIONS, "every section, no change list read")
"""Every section, for a run that read no change list."""


def sections_of(path: str) -> frozenset[GateSection] | None:
    """Give the sections the first :data:`SECTIONS_BY_PATH` entry matching ``path`` names.

    Args:
        path: A path from the checkout's root, with ``/`` separators.

    Returns:
        The sections, or ``None`` when no entry matches.
    """
    for prefix, sections in SECTIONS_BY_PATH:
        if path == prefix or (prefix.endswith("/") and path.startswith(prefix)):
            return sections
    return None


def choose(paths: Iterable[str], *, dependencies_changed: bool) -> dict[GateSection, list[str]]:
    """Map changed paths to the sections they reach.

    Args:
        paths: The changed paths, from the checkout's root.
        dependencies_changed: Whether the committed ``pyproject.toml``'s
            ``[project].dependencies`` changed, or a version the committed ``uv.lock`` locks
            for them or theirs.

    Returns:
        Each section a path reaches, with the paths that reach it in their order. A path
        no entry matches reaches every section when it is under ``src/`` and none
        otherwise; ``pyproject.toml`` and ``uv.lock`` reach every section only with the
        dependencies changed.
    """
    chosen: dict[GateSection, list[str]] = {}
    for path in paths:
        if path in {PYPROJECT, UV_LOCK}:
            reached = ORDER_SECTIONS if dependencies_changed else frozenset[GateSection]()
        else:
            found = sections_of(path)
            unknown = ORDER_SECTIONS if path.startswith("src/") else frozenset[GateSection]()
            reached = unknown if found is None else found
        for section in in_order(reached):
            chosen.setdefault(section, []).append(path)
    return chosen


def dependencies(text: str | None) -> object:
    """Read ``[project].dependencies`` from a ``pyproject.toml``'s text.

    Args:
        text: The file's text, or ``None`` when it couldn't be read.

    Returns:
        The dependencies as parsed, or ``None`` when the text is absent or not TOML, or
        holds no ``[project]`` table or no dependencies in it.
    """
    if text is None:
        return None
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    project: object = parsed.get("project")
    return project.get("dependencies") if isinstance(project, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] -- TOML tables are untyped


def locked_runtime(text: str | None) -> object:
    """Read the versions a ``uv.lock`` locks for the package's dependencies and theirs.

    A dev tool's bump changes none of them, so it reaches no section; a bump of the HTTP stack
    every order goes through does.

    Args:
        text: The file's text, or ``None`` when it couldn't be read.

    Returns:
        Each package the package needs, directly or through another, extras included, by name,
        with its locked versions; ``None`` when the text is absent or not TOML.
    """
    if text is None:
        return None
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    entries: dict[str, list[dict[str, Any]]] = {}
    for package in parsed.get("package", []):
        entries.setdefault(str(package.get("name")), []).append(package)
    locked: dict[str, list[str]] = {}
    needed = [PROJECT]
    while needed:
        name = needed.pop()
        if name in locked:
            continue
        found = entries.get(name, [])
        locked[name] = sorted(str(package.get("version")) for package in found)
        for package in found:
            extras = package.get("optional-dependencies", {}).values()
            wanted = [*package.get("dependencies", []), *chain(*extras)]
            needed.extend(str(dependency.get("name")) for dependency in wanted)
    return locked


def read_selection(only: Iterable[GateSection], git: Git = run_git) -> Selection:
    """Read the changes since the last passing gate and choose the run's sections.

    Args:
        only: The sections ``--only`` names; empty to choose by the changes.
        git: Runs ``git`` in the checkout.

    Returns:
        The selection. ``--only`` decides the sections when given; the changes then only
        say which sections it left out. Without a readable ``HEAD``, every section runs
        unless ``--only`` names some.
    """
    named = frozenset(only)
    head = _line(git(["rev-parse", "--verify", "HEAD"]))
    if head is None:
        fallback = "every section, git not read"
        return selecting(named, "--only") if named else selecting(ORDER_SECTIONS, fallback)
    found = _base(git)
    if found is None:
        changes = dict.fromkeys(
            in_order(ORDER_SECTIONS), "every section, no gate pass or release tag"
        )
        base = "no gate pass or release tag"
    else:
        commit, base = found
        changes = _changes(git, commit, head)
    if named:
        chosen = {section: "--only" for section in in_order(named) if section in ORDER_SECTIONS}
        left_out = frozenset(changes) - named
        return Selection(base, chosen, head, left_out)
    return Selection(base, changes, head)


def record_pass(selection: Selection, git: Git = run_git, *, not_run: Sequence[str] = ()) -> str:
    """Move :data:`PASSED_TAG` to the commit a passing run ran on, when it ran every section.

    The tag stays where it is while a tracked file has uncommitted edits, or when a step of a
    chosen section didn't run or left its question open.

    Args:
        selection: The run's selection.
        git: Runs ``git`` in the checkout.
        not_run: The steps of the chosen sections that didn't run or left their question
            open, as the run gives them.

    Returns:
        The line saying where the tag now is, or why it didn't move.
    """
    if selection.head is None:
        return f"{PASSED_TAG} not moved: git was not read"
    unrun = _unrun(selection, not_run)
    if unrun is not None:
        return f"{PASSED_TAG} not moved: {unrun}"
    # The run passed on HEAD plus the edits; tagging HEAD would let a discarded edit hide
    # its sections from the next run.
    edits = git(["status", "--porcelain", "--untracked-files=no"])
    if edits is None:
        return f"{PASSED_TAG} not moved: git status failed"
    if edits.strip():
        return f"{PASSED_TAG} not moved: uncommitted edits"
    if git(["tag", "--force", PASSED_TAG, selection.head]) is None:
        return f"{PASSED_TAG} not moved: git tag failed"
    return f"{PASSED_TAG} moved to {selection.head[:12]}"


def _unrun(selection: Selection, not_run: Sequence[str]) -> str | None:
    if selection.left_out:
        names = ", ".join(section.value for section in in_order(selection.left_out))
        return f"--only left out {names}"
    return f"not run: {', '.join(not_run)}" if not_run else None


def _base(git: Git) -> tuple[str, str] | None:
    passed = _line(git(["rev-parse", "--verify", "--quiet", f"refs/tags/{PASSED_TAG}^{{commit}}"]))
    if passed is not None:
        return passed, f"tag {PASSED_TAG} ({passed[:12]})"
    release = _line(
        git(["describe", "--tags", "--abbrev=0", "--match", RELEASE_TAG_PATTERN, "HEAD"])
    )
    if release is not None:
        return release, f"release tag {release}"
    return None


def _changes(git: Git, base: str, head: str) -> dict[GateSection, str]:
    diffed = git(["diff", "--name-only", "--no-renames", base])
    untracked = git(["ls-files", "--others", "--exclude-standard", "--", "src/"])
    if diffed is None or untracked is None:
        return dict.fromkeys(in_order(ORDER_SECTIONS), "every section, git diff failed")
    paths = [path for path in (*diffed.splitlines(), *untracked.splitlines()) if path]
    chosen = choose(paths, dependencies_changed=_dependencies_changed(git, base, head, paths))
    return {section: _shown(found) for section, found in chosen.items()}


def _dependencies_changed(git: Git, base: str, head: str, paths: Sequence[str]) -> bool:
    return any(
        _changed(git, base, head, path, read)
        for path, read in ((PYPROJECT, dependencies), (UV_LOCK, locked_runtime))
        if path in paths
    )


def _changed(
    git: Git, base: str, head: str, path: str, read: Callable[[str | None], object]
) -> bool:
    before, after = (read(git(["show", f"{commit}:{path}"])) for commit in (base, head))
    # A side that can't be read, or has no dependencies list, counts as a change.
    return before is None or after is None or before != after


def _shown(paths: Sequence[str]) -> str:
    shown = ", ".join(paths[:PATHS_SHOWN])
    more = len(paths) - PATHS_SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def _line(output: str | None) -> str | None:
    found = (output or "").strip()
    return found or None
