"""Tests that the unit suite's coverage floor is defined once and applied by `make test` and CI.

The floor (#68) is ``COVERAGE_FLOOR`` in the Makefile. ``make test`` applies it with
``--cov-fail-under=$(COVERAGE_FLOOR)``, and CI's ``test`` job runs ``make test`` on its
legs, which must be the lowest and highest Python the classifiers in ``pyproject.toml`` list.
A second definition, a literal value beside it or a leg that skips ``make test`` would let
the suite pass below the floor. The highest leg also syncs the docs group, without which the
tests that build pages with Sphinx skip. ``make test-versions`` runs the Pythons
``PYTHON_VERSIONS`` lists, which must be the classifiers' too, so adding or dropping a
classifier fails here until the Makefile and CI follow. It syncs the docs group on each of
them but those below the group's own ``requires-python``, which its recipe names. CI's
``check`` job must not need the ``wider`` job, so asking a manual run for the wider legs
can't change its result. The planted cases edit a copy of the real files, so they keep
holding as later changes extend them.
"""

import re
import tomllib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypeVar

import pytest
import workflow_text
from workflow_text import item_keys, job_block, job_steps, workflow_lines

pytestmark = pytest.mark.unit

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"
PYPROJECT = MAKEFILE.parent / "pyproject.toml"
VERSIONS = "PYTHON_VERSIONS"
FLOOR = "COVERAGE_FLOOR"
FLOOR_REF = f"$({FLOOR})"
FLOOR_ARG = f"--cov-fail-under={FLOOR_REF}"
NOT_APPLIED = f"make test's pytest command does not apply {FLOOR_ARG}"
MAKE_TEST = "run: make test"
DOCS_FLAG = "docs-group: true"
DOCS_SYNC = "${{ matrix.docs-group && '--group docs' || '' }}"

# A variable assignment, optionally target-specific (`test: NAME := value`).
_ASSIGNMENT = re.compile(
    r"^(?P<target>[^:#=\t]+:\s*)?(?:(?:export|override)\s+)*"
    r"(?P<name>[A-Za-z_][\w.-]*)\s*(?P<op>::=|:=|\?=|\+=|!=|=)\s*(?P<value>.*)$"
)
_REFERENCE = re.compile(r"\$[({]([A-Za-z_][\w.-]*)[)}]")
_STRAY_FLOOR = re.compile(rf"--cov-fail-under(?!={re.escape(FLOOR_REF)})")
_MATRIX = re.compile(r"^ +python-version: \[(?P<legs>.*)\]$")
_CLASSIFIER = re.compile(r"^Programming Language :: Python :: (3\.\d+)$")
_NEEDS = re.compile(r"^ {4}needs: \[(?P<jobs>.*)\]$")
# A step's condition, as its first key (`      - if:`) or a later one (`        if:`).
_STEP_CONDITION = re.compile(r"^(?: {6}- | {8})if:")
# test-versions' docs-group switch: `[ "$$v" = 3.11 ] || echo --group docs`.
_DOCS_SKIP = re.compile(r'\[ "\$\$v" = (?P<version>[\d.]+) \] \|\| echo --group docs')
_FLOOR_SPEC = re.compile(r"^>=\s*(?P<version>\d+\.\d+)$")

_T = TypeVar("_T")


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def supported_pythons(pyproject: str) -> list[str]:
    """Return the Python versions the ``pyproject.toml`` classifiers list, in their order."""
    classifiers = tomllib.loads(pyproject)["project"]["classifiers"]
    return [match[1] for classifier in classifiers if (match := _CLASSIFIER.match(classifier))]


def ci_legs(pyproject: str) -> tuple[str, str]:
    """Return the lowest and highest Python the classifiers list, the legs CI's test job runs."""
    supported = sorted(supported_pythons(pyproject), key=version_key)
    assert supported, "pyproject.toml's classifiers list no Python 3.x version"
    return supported[0], supported[-1]


LEGS = ci_legs(PYPROJECT.read_text(encoding="utf-8"))


def only(found: Iterable[_T], what: str) -> _T:
    """Return the one item of ``found``, failing with ``what`` when there are none or several."""
    items = list(found)
    assert len(items) == 1, f"expected one {what}, found {len(items)}"
    return items[0]


def logical_lines(makefile: str) -> list[str]:
    """Return the Makefile's lines with each backslash continuation joined to its line."""
    lines: list[str] = []
    pending = ""
    for line in makefile.splitlines():
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        lines.append(pending + line)
        pending = ""
    return [*lines, pending] if pending else lines


def assignments(makefile: str) -> list[re.Match[str]]:
    """Return the Makefile's variable assignments, recipe and comment lines left out."""
    found = (_ASSIGNMENT.match(line) for line in logical_lines(makefile) if line[:1] != "\t")
    return [match for match in found if match]


def expand(text: str, makefile: str) -> str:
    """Expand the Makefile's own variables in ``text``, leaving ``$(COVERAGE_FLOOR)`` as written."""
    values: dict[str, str] = {}
    for match in assignments(makefile):
        if not match["target"]:
            name, value = match["name"], match["value"]
            values[name] = f"{values.get(name, '')} {value}" if match["op"] == "+=" else value

    def substitute(reference: re.Match[str]) -> str:
        name = reference[1]
        return reference[0] if name == FLOOR else values.get(name, reference[0])

    # Bounded, so a variable that refers to itself can't loop.
    for _ in range(len(values) + 1):
        expanded = _REFERENCE.sub(substitute, text)
        if expanded == text:
            break
        text = expanded
    return text


def recipe(makefile: str, target: str) -> list[str]:
    """Return a target's recipe lines, its comment lines left out."""
    lines = logical_lines(makefile)
    header = re.compile(rf"^{re.escape(target)}\s*:(?!=)")
    start = next(i for i, line in enumerate(lines) if header.match(line))
    body: list[str] = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        if not line.strip().startswith("#"):
            body.append(line)
    return body


def stray_floors(text: str, source: str) -> list[str]:
    """Name each ``--cov-fail-under`` in ``text`` that doesn't apply ``$(COVERAGE_FLOOR)``."""
    return [f"{source}: {line.strip()}" for line in text.splitlines() if _STRAY_FLOOR.search(line)]


def makefile_problems(makefile: str) -> list[str]:
    """Return what keeps the Makefile from defining the floor once and applying it in make test."""
    problems: list[str] = []
    floors = [match for match in assignments(makefile) if match["name"] == FLOOR]
    if len(floors) != 1:
        problems.append(f"{FLOOR} is assigned {len(floors)} times")
    commands = [line for line in recipe(makefile, "test") if "pytest" in line]
    if not commands or any(FLOOR_ARG not in expand(line, makefile) for line in commands):
        problems.append(NOT_APPLIED)
    return problems + stray_floors(makefile, "Makefile")


def ci_problems(legs: tuple[str, str] = LEGS) -> list[str]:
    """Return what keeps ci.yml's test job from running make test on each of ``legs``."""
    problems = stray_floors("\n".join(workflow_lines("ci.yml")), "ci.yml")
    block = job_block("ci.yml", "test")
    matrix = next((match for line in block if (match := _MATRIX.match(line))), None)
    found: set[str] = (
        {leg.strip().strip("\"'") for leg in matrix["legs"].split(",")} if matrix else set()
    )
    problems += [
        f"the test job's matrix has no Python {leg} leg" for leg in legs if leg not in found
    ]
    # The matrix has the one axis, so any exclude drops a leg the list above still names.
    if any(line.strip() == "exclude:" for line in block):
        problems.append("the test job's matrix excludes a leg")
    runs = [
        step for step in job_steps(block) if any(line.strip(" -") == MAKE_TEST for line in step)
    ]
    if not runs:
        problems.append("the test job runs no make test step")
    elif all(any(_STEP_CONDITION.match(line) for line in step) for step in runs):
        problems.append("the test job's make test step runs only under a condition")
    return problems


def check_needs() -> set[str]:
    """Return the jobs ci.yml's ``check`` job needs, from its one-line ``needs:`` list."""
    needs = only(
        (match for line in job_block("ci.yml", "check") if (match := _NEEDS.match(line))),
        "one-line `needs: [...]` list in ci.yml's check job",
    )
    return {job.strip() for job in needs["jobs"].split(",")}


def docs_group_problems(highest: str = LEGS[-1]) -> list[str]:
    """Return what keeps ci.yml's test job from syncing the docs group on its ``highest`` leg."""
    raw = job_block("ci.yml", "test")
    block = [line.strip() for line in raw]
    problems: list[str] = []
    item = f'- python-version: "{highest}"'
    leg = block.index(item) if item in block else None
    if leg is None or DOCS_FLAG not in item_keys(raw, leg):
        problems.append(f"the test job's matrix doesn't give the {highest} leg the docs group")
    if not any("uv sync" in line and DOCS_SYNC in line for line in block):
        problems.append("the test job's sync doesn't take the docs group the matrix gives")
    return problems


def docs_skip_problems(makefile: str, pyproject: str) -> list[str]:
    """Return how test-versions' docs-group skip differs from the group's Python floor."""
    spec = tomllib.loads(pyproject)["tool"]["uv"]["dependency-groups"]["docs"]["requires-python"]
    floor = _FLOOR_SPEC.match(spec)
    if floor is None:
        return [f"the docs group's requires-python {spec!r} isn't a >= floor"]
    versions = only(
        (match["value"] for match in assignments(makefile) if match["name"] == VERSIONS),
        f"{VERSIONS} assignment in the Makefile",
    ).split()
    below = [v for v in versions if version_key(v) < version_key(floor["version"])]
    skipped = [
        m["version"]
        for line in recipe(makefile, "test-versions")
        for m in _DOCS_SKIP.finditer(line)
    ]
    if skipped != below:
        return [f"test-versions skips the docs group on {skipped}, its floor rules out {below}"]
    return []


def replaced(text: str, old: str, new: str) -> str:
    """Return ``text`` with ``old`` replaced, failing if the real file no longer holds it."""
    assert old in text, f"planted case needs {old!r} in the real file"
    return text.replace(old, new)


def floor_line(makefile: str) -> str:
    match = only(
        (match for match in assignments(makefile) if match["name"] == FLOOR),
        f"{FLOOR} assignment in the Makefile",
    )
    return match[0]


@pytest.fixture(scope="module")
def makefile() -> str:
    return MAKEFILE.read_text(encoding="utf-8")


def test_makefile_defines_and_applies_the_floor_once(makefile: str) -> None:
    assert makefile_problems(makefile) == []


def test_ci_runs_make_test_on_both_legs() -> None:
    assert ci_problems() == []


def test_ci_syncs_the_docs_group_on_the_highest_leg() -> None:
    assert docs_group_problems() == []


def test_check_does_not_need_the_wider_job() -> None:
    needs = check_needs()

    assert "test" in needs
    assert "wider" not in needs


def test_check_needs_reads_a_planted_wider_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (workflow_text.WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    (tmp_path / "ci.yml").write_text(
        replaced(text, "needs: [lint,", "needs: [wider, lint,"), "utf-8"
    )
    monkeypatch.setattr(workflow_text, "WORKFLOWS", tmp_path)

    assert "wider" in check_needs()


def test_make_test_versions_runs_each_supported_python(makefile: str) -> None:
    supported = supported_pythons(PYPROJECT.read_text(encoding="utf-8"))
    versions = only(
        (match["value"] for match in assignments(makefile) if match["name"] == VERSIONS),
        f"{VERSIONS} assignment in the Makefile",
    )

    assert supported
    assert versions.split() == supported


def test_make_test_versions_skips_the_docs_group_only_below_its_floor(makefile: str) -> None:
    assert docs_skip_problems(makefile, PYPROJECT.read_text(encoding="utf-8")) == []


def classifier(version: str) -> str:
    return f'    "Programming Language :: Python :: {version}",\n'


def test_flags_ci_legs_behind_a_newer_highest_python() -> None:
    lowest, highest = LEGS
    newer = f"3.{version_key(highest)[1] + 1}"
    pyproject = replaced(
        PYPROJECT.read_text(encoding="utf-8"),
        classifier(highest),
        classifier(highest) + classifier(newer),
    )
    legs = ci_legs(pyproject)

    assert legs == (lowest, newer)
    assert ci_problems(legs) == [f"the test job's matrix has no Python {newer} leg"]
    assert docs_group_problems(legs[-1]) == [
        f"the test job's matrix doesn't give the {newer} leg the docs group"
    ]


def test_flags_ci_legs_still_on_a_dropped_lowest_python() -> None:
    lowest = LEGS[0]
    pyproject = replaced(PYPROJECT.read_text(encoding="utf-8"), classifier(lowest), "")
    legs = ci_legs(pyproject)

    assert legs[0] != lowest
    assert ci_problems(legs) == [f"the test job's matrix has no Python {legs[0]} leg"]


def test_flags_a_docs_floor_the_makefile_doesnt_follow(makefile: str) -> None:
    pyproject = replaced(
        PYPROJECT.read_text(encoding="utf-8"),
        'docs = { requires-python = ">=3.12" }',
        'docs = { requires-python = ">=3.13" }',
    )

    assert docs_skip_problems(makefile, pyproject) == [
        "test-versions skips the docs group on ['3.11'], its floor rules out ['3.11', '3.12']"
    ]


def test_flags_the_floor_assigned_twice(makefile: str) -> None:
    planted = f"{makefile}\n{FLOOR} := 80\n"
    assert makefile_problems(planted) == [f"{FLOOR} is assigned 2 times"]


def test_flags_a_target_specific_floor(makefile: str) -> None:
    planted = f"{makefile}\ntest: {FLOOR} := 0\n"
    assert makefile_problems(planted) == [f"{FLOOR} is assigned 2 times"]


def test_flags_the_floor_not_assigned(makefile: str) -> None:
    planted = replaced(makefile, floor_line(makefile) + "\n", "")
    assert makefile_problems(planted) == [f"{FLOOR} is assigned 0 times"]


def test_flags_the_carrying_variable_losing_the_argument(makefile: str) -> None:
    planted = replaced(makefile, FLOOR_ARG, "--cov")
    assert makefile_problems(planted) == [NOT_APPLIED]


def test_flags_make_test_no_longer_reaching_the_argument(makefile: str) -> None:
    command = only(
        (line for line in recipe(makefile, "test") if "pytest" in line),
        "pytest command in make test's recipe",
    )
    planted = replaced(makefile, command, re.sub(r"\$\(\w+\)", "--cov", command))
    assert makefile_problems(planted) == [NOT_APPLIED]


def test_flags_a_second_pytest_command_without_the_argument(makefile: str) -> None:
    planted = re.sub(
        r"^(test\s*:.*)$", "\\1\n\tpytest -m unit", makefile, count=1, flags=re.MULTILINE
    )
    assert planted != makefile
    assert makefile_problems(planted) == [NOT_APPLIED]


def test_accepts_the_argument_written_directly(makefile: str) -> None:
    command = only(
        (line for line in recipe(makefile, "test") if "pytest" in line),
        "pytest command in make test's recipe",
    )
    planted = replaced(makefile, command, f'\tpytest -m "not integration" {FLOOR_ARG}')
    assert makefile_problems(planted) == []


@pytest.mark.parametrize("argument", ["--cov-fail-under=90", "--cov-fail-under 90"])
def test_flags_a_literal_value_in_the_makefile(makefile: str, argument: str) -> None:
    planted = f"{makefile}\nSLOW_ARGS = {argument}\n"
    assert makefile_problems(planted) == [f"Makefile: SLOW_ARGS = {argument}"]


@pytest.fixture
def plant_ci(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Point ``workflow_text`` at a copy of ci.yml; return a function that edits its test job.

    The function replaces the test job's line whose stripped text is ``old`` with ``new``.
    """
    copy = tmp_path / "ci.yml"
    copy.write_text((workflow_text.WORKFLOWS / "ci.yml").read_text(encoding="utf-8"), "utf-8")
    monkeypatch.setattr(workflow_text, "WORKFLOWS", tmp_path)

    def plant(old: str, *new: str) -> None:
        lines = workflow_lines("ci.yml")
        start = lines.index("  test:", lines.index("jobs:"))
        end = start + len(job_block("ci.yml", "test"))
        at = next(i for i in range(start, end) if lines[i].strip() == old)
        copy.write_text("\n".join([*lines[:at], *new, *lines[at + 1 :]]) + "\n", "utf-8")

    return plant


@pytest.mark.parametrize("dropped", LEGS)
def test_flags_a_dropped_leg(plant_ci: Callable[..., None], dropped: str) -> None:
    matrix = next(line for line in job_block("ci.yml", "test") if _MATRIX.match(line))
    kept = ", ".join(f'"{leg}"' for leg in LEGS if leg != dropped)
    plant_ci(matrix.strip(), f"        python-version: [{kept}]")
    assert ci_problems() == [f"the test job's matrix has no Python {dropped} leg"]


def test_flags_the_test_job_no_longer_running_make_test(plant_ci: Callable[..., None]) -> None:
    plant_ci(f"- {MAKE_TEST}", '      - run: pytest -m "not integration"')
    assert ci_problems() == ["the test job runs no make test step"]


CONDITION = "if: matrix.python-version == '3.14'"


@pytest.mark.parametrize(
    "step",
    [
        pytest.param((f"      - {MAKE_TEST}", f"        {CONDITION}"), id="condition-after-run"),
        pytest.param((f"      - {CONDITION}", f"        {MAKE_TEST}"), id="condition-first"),
    ],
)
def test_flags_make_test_on_one_leg_only(
    plant_ci: Callable[..., None], step: tuple[str, str]
) -> None:
    plant_ci(f"- {MAKE_TEST}", *step)
    assert ci_problems() == ["the test job's make test step runs only under a condition"]


def test_flags_a_leg_excluded_from_the_matrix(plant_ci: Callable[..., None]) -> None:
    matrix = next(line for line in job_block("ci.yml", "test") if _MATRIX.match(line))
    plant_ci(matrix.strip(), matrix, "        exclude:", '          - python-version: "3.14"')
    assert ci_problems() == ["the test job's matrix excludes a leg"]


def test_flags_a_literal_value_in_the_workflow(plant_ci: Callable[..., None]) -> None:
    step = "      - run: pytest --cov --cov-fail-under=90"
    plant_ci(f"- {MAKE_TEST}", f"      - {MAKE_TEST}", step)
    assert ci_problems() == [f"ci.yml: {step.strip()}"]


def test_flags_the_highest_leg_without_the_docs_group(plant_ci: Callable[..., None]) -> None:
    plant_ci(DOCS_FLAG, "            other: true")
    assert docs_group_problems() == [
        f"the test job's matrix doesn't give the {LEGS[-1]} leg the docs group"
    ]


def test_accepts_the_docs_group_anywhere_in_the_highest_item(plant_ci: Callable[..., None]) -> None:
    plant_ci(
        DOCS_FLAG, "            # a comment", "            other: true", f"            {DOCS_FLAG}"
    )
    assert docs_group_problems() == []


def test_flags_the_docs_group_given_to_another_item(plant_ci: Callable[..., None]) -> None:
    plant_ci(DOCS_FLAG, '          - python-version: "3.13"', f"            {DOCS_FLAG}")
    assert docs_group_problems() == [
        f"the test job's matrix doesn't give the {LEGS[-1]} leg the docs group"
    ]


def test_flags_a_sync_that_ignores_the_docs_group(plant_ci: Callable[..., None]) -> None:
    sync = only(
        (line for line in job_block("ci.yml", "test") if "uv sync" in line),
        "uv sync line in ci.yml's test job",
    )
    plant_ci(sync.strip(), sync.replace(f" {DOCS_SYNC}", ""))
    assert docs_group_problems() == [
        "the test job's sync doesn't take the docs group the matrix gives"
    ]
