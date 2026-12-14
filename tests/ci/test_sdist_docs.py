"""Tests that the sdist ships every ``docs/`` file its own test suite reads.

The sdist ships the source, the tests and the root ``conftest.py`` so its suite runs, and
each ``docs/`` file that suite reads, named one by one in
``[tool.hatch.build.targets.sdist]``'s ``include`` and listed at the end of
``docs/scaffold.md``'s Publishing section. These tests build an sdist-shaped copy of the
checkout from that table with ``git ls-files``, offline (``uv build`` would fetch the build
backend), run the shipped test modules that can read ``docs/`` in it, and check the table
against the list, so a page the suite starts reading fails here until both name it.

The modules run are a superset: those naming the ``docs`` directory, and those importing a
``tests`` support module that names it. A module reading a ``docs/`` file without naming
the directory (through a path it got elsewhere) escapes the selection; the upgrade is
running every shipped module, at the cost of a second unit-suite run.
"""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from workflow_text import MissingSectionError, find_line

pytestmark = pytest.mark.unit

CHECKOUT = Path(__file__).resolve().parents[2]
SCAFFOLD = "docs/scaffold.md"
LEAD = "The sdist ships these `docs/` files, which its own test suite reads:"
# The directory named as a path: a "docs" path part, or a path under docs/.
DOCS_NAME = re.compile(r"""["']docs["']|\bdocs/""")
_BULLET = re.compile(r"^- `(docs/[^`]+)`$")
_GLOB = re.compile(r"[*?[]")
_SUMMARY = re.compile(r"^(?:FAILED|ERROR) (\S+)", re.MULTILINE)
_MISSING_DOCS = re.compile(r"No such file or directory: '[^']*?[/\\]docs[/\\]+([^']+)'")
# The parent run's settings: a child run under them would write coverage data into the
# checkout and count toward the floor, or take options meant for the parent.
_PARENT_ONLY = ("COV_CORE_", "COVERAGE_", "PYTEST_ADDOPTS")


def sdist_table(pyproject_text: str) -> tuple[list[str], list[str]]:
    """Return the sdist's ``include`` and ``exclude`` entries."""
    table = tomllib.loads(pyproject_text)["tool"]["hatch"]["build"]["targets"]["sdist"]
    return list(table["include"]), list(table.get("exclude", []))


def under_docs(entry: str) -> bool:
    return entry == "docs" or entry.startswith("docs/")


def pattern_problems(include: list[str], exclude: list[str]) -> list[str]:
    """Name each ``docs/`` entry that isn't a file's path, so the list can match it."""
    return [
        f"sdist {key} entry {entry!r} is a pattern, not a docs/ file's path"
        for key, entries in (("include", include), ("exclude", exclude))
        for entry in entries
        if under_docs(entry) and (entry == "docs" or entry.endswith("/") or _GLOB.search(entry))
    ]


def listed_docs(scaffold_text: str) -> list[str]:
    """Return the ``docs/`` files the bullets after ``docs/scaffold.md``'s lead line list.

    Raises:
        MissingSectionError: The page has no lead line.
    """
    lines = scaffold_text.splitlines()
    at = find_line(lines, LEAD, SCAFFOLD) + 1
    while at < len(lines) and not lines[at]:
        at += 1
    listed: list[str] = []
    for line in lines[at:]:
        bullet = _BULLET.match(line)
        if bullet is None:
            break
        listed.append(bullet[1])
    return listed


def list_problems(include: list[str], listed: list[str]) -> list[str]:
    """Name each ``docs/`` file the ``include`` and the list don't both hold."""
    shipped = [entry for entry in include if under_docs(entry)]
    return [
        f"{entry}: in the sdist include, not in {SCAFFOLD}'s list"
        for entry in shipped
        if entry not in listed
    ] + [
        f"{entry}: in {SCAFFOLD}'s list, not in the sdist include"
        for entry in listed
        if entry not in shipped
    ]


def sdist_copy(include: list[str], exclude: list[str], dest: Path) -> Path:
    """Copy the tracked files ``include`` and ``exclude`` select, and ``pyproject.toml``."""
    for entry in include:
        tracked = subprocess.run(  # noqa: S603 -- git with the table's own entries
            ["git", "-C", str(CHECKOUT), "ls-files", "-z", "--", entry],  # noqa: S607 -- the git on PATH
            capture_output=True,
            check=True,
            text=True,
            encoding="utf-8",
        ).stdout
        for name in filter(None, tracked.split("\0")):
            if any(name == gone or name.startswith(f"{gone}/") for gone in exclude):
                continue
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(CHECKOUT / name, dest / name)
    shutil.copyfile(CHECKOUT / "pyproject.toml", dest / "pyproject.toml")
    return dest


def docs_readers(root: Path) -> list[str]:
    """Return the test modules under ``root/tests`` that can read a ``docs/`` file.

    Those naming the ``docs`` directory, and those importing a non-test module under
    ``tests/`` that names it.
    """
    texts = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in (root / "tests").rglob("*.py")
    }
    support = [
        name.removesuffix(".py").replace("/", ".")
        for name, text in texts.items()
        if not Path(name).name.startswith("test_") and DOCS_NAME.search(text)
    ]
    imports = [
        re.compile(rf"^\s*(?:from|import) {re.escape(module)}\b", re.MULTILINE)
        for module in support
    ]
    return sorted(
        name
        for name, text in texts.items()
        if Path(name).name.startswith("test_")
        and (DOCS_NAME.search(text) or any(found.search(text) for found in imports))
    )


def suite_problems(root: Path, modules: list[str]) -> list[str]:
    """Run ``modules`` in ``root`` and name each test failing there and each missing file."""
    run = subprocess.run(  # noqa: S603 -- this interpreter's pytest on the copy's modules
        [sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", *modules],
        cwd=root,
        env={k: v for k, v in os.environ.items() if not k.startswith(_PARENT_ONLY)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    if run.returncode == 0:
        return []
    output = run.stdout + run.stderr
    missing = {re.sub(r"[/\\]+", "/", name) for name in _MISSING_DOCS.findall(output)}
    problems = [f"{node}: fails in the sdist copy" for node in _SUMMARY.findall(output)]
    problems += [f"docs/{name}: missing from the sdist copy" for name in sorted(missing)]
    return problems or [f"pytest exited {run.returncode} in the sdist copy:\n{output}"]


def real_table() -> tuple[list[str], list[str]]:
    return sdist_table((CHECKOUT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def shipped(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An sdist-shaped copy of the checkout, built from the real table."""
    return sdist_copy(*real_table(), tmp_path_factory.mktemp("sdist"))


def test_each_docs_entry_names_a_file() -> None:
    assert pattern_problems(*real_table()) == []


@pytest.mark.parametrize(
    ("key", "entry"),
    [
        ("include", "docs/*.md"),
        ("include", "docs/api-convention.m?"),
        ("include", "docs/[a]pi-convention.md"),
        ("include", "docs/"),
        ("include", "docs"),
        ("exclude", "docs/_build/*"),
    ],
)
def test_a_docs_pattern_is_named(key: str, entry: str) -> None:
    include, exclude = real_table()
    (include if key == "include" else exclude).append(entry)
    assert pattern_problems(include, exclude) == [
        f"sdist {key} entry {entry!r} is a pattern, not a docs/ file's path"
    ]


def test_the_scaffold_list_holds_the_include_docs_files() -> None:
    include, _ = real_table()
    listed = listed_docs((CHECKOUT / SCAFFOLD).read_text(encoding="utf-8"))
    assert listed == [entry for entry in include if under_docs(entry)]
    assert "docs/api-convention.md" in listed
    assert list_problems(include, listed) == []


def test_a_list_missing_a_bullet_is_named() -> None:
    include, _ = real_table()
    text = (CHECKOUT / SCAFFOLD).read_text(encoding="utf-8")
    entry = listed_docs(text)[0]
    bullet = f"- `{entry}`\n"
    assert text.count(bullet) == 1
    assert list_problems(include, listed_docs(text.replace(bullet, ""))) == [
        f"{entry}: in the sdist include, not in {SCAFFOLD}'s list"
    ]


def test_a_listed_file_the_include_lacks_is_named() -> None:
    include, _ = real_table()
    listed = listed_docs((CHECKOUT / SCAFFOLD).read_text(encoding="utf-8"))
    assert list_problems([e for e in include if e != listed[0]], listed) == [
        f"{listed[0]}: in {SCAFFOLD}'s list, not in the sdist include"
    ]


def test_a_scaffold_without_the_lead_line_raises_naming_it() -> None:
    text = (CHECKOUT / SCAFFOLD).read_text(encoding="utf-8")
    assert text.count(LEAD) == 1
    with pytest.raises(MissingSectionError, match=re.escape(f"{SCAFFOLD}: no {LEAD!r} line")):
        listed_docs(text.replace(LEAD, "The sdist ships:"))


def test_the_selection_reaches_readers_through_support_modules(shipped: Path) -> None:
    readers = docs_readers(shipped)
    assert "tests/test_convention.py" in readers
    # Names no docs path itself: it reads the convention page through tests/convention.py.
    through_support = "tests/streaming/test_surface.py"
    assert through_support in readers
    assert not DOCS_NAME.search((shipped / through_support).read_text(encoding="utf-8"))
    assert "from tests.convention import" in (shipped / through_support).read_text(encoding="utf-8")
    assert not [name for name in readers if name.startswith("tests/ci/")]


def test_the_sdist_copy_runs_its_docs_readers(shipped: Path) -> None:
    assert not (shipped / "tests" / "ci").exists()
    assert suite_problems(shipped, docs_readers(shipped)) == []


def test_a_copy_without_a_docs_file_its_suite_reads_fails(tmp_path: Path) -> None:
    include, exclude = real_table()
    include.remove("docs/api-convention.md")
    copy = sdist_copy(include, exclude, tmp_path)
    problems = suite_problems(copy, docs_readers(copy))
    assert [
        problem
        for problem in problems
        if problem.startswith(
            ("tests/test_convention.py::", "tests/test_failure_notes_in_docs.py::")
        )
    ]
    assert "docs/api-convention.md: missing from the sdist copy" in problems
