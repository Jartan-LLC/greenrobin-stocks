"""Tests that the unit suite's coverage floor is defined once and applied by `make test` and CI.

The floor (#68) is ``COVERAGE_FLOOR`` in the Makefile. ``make test`` and ``make test-versions``
apply it with ``--cov-fail-under=$(COVERAGE_FLOOR)``, and CI's ``test`` job runs ``make test``
on its legs, which must be the lowest and highest Python the classifiers in ``pyproject.toml``
list. A leg the matrix gives ``no-coverage`` passes ``COVERAGE_ARGS=`` to ``make test``, which
runs every test without coverage or the floor; the highest leg must not have it. A floor that
differs by target, a value captured before the floor was set, a literal value beside it, a leg
that skips ``make test`` or a highest leg without coverage would let the suite pass below the
floor.
The highest leg also syncs the docs group, without which the tests that build pages with Sphinx
skip. ``make test-versions`` runs the Pythons ``PYTHON_VERSIONS`` lists, which must be the
classifiers' too, so adding or dropping a classifier fails here until the Makefile and CI
follow. It syncs the docs group on each of them but those below the group's own
``requires-python``, which its recipe names. CI's ``check`` job must not need the ``wider``
job, so asking a manual run for the wider legs can't change its result.

Nothing here parses either file. The Makefile is read by ``make`` itself, with options GNU Make
3.81 has (macOS ships it): ``make -n <target>`` prints a target's recipe expanded, and
``make -p -q`` prints its database, where a global variable's line is ``NAME := value`` or
``NAME = value``, recursive values and recipes left unexpanded. ``ci.yml`` is read with PyYAML's
``safe_load``. The planted cases edit a copy of the real files, so they keep holding as later
changes extend them.
"""

import os
import re
import shlex
import subprocess
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
import yaml
from release_step import posix_shell

pytestmark = pytest.mark.unit

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"
PYPROJECT = MAKEFILE.parent / "pyproject.toml"
CI = MAKEFILE.parent / ".github" / "workflows" / "ci.yml"
FLOOR = "COVERAGE_FLOOR"
FLOOR_ARG = f"--cov-fail-under=$({FLOOR})"
# The targets whose pytest commands apply the floor.
TARGETS = ("test", "test-versions")
# make test's pytest command, as the Makefile writes it.
TEST_COMMAND = '\tpytest -m "not integration" $(COVERAGE_ARGS)\n'
NO_COVERAGE = "no-coverage"
MAKE_TEST = f"make test ${{{{ matrix.{NO_COVERAGE} && 'COVERAGE_ARGS=' || '' }}}}"
DOCS_SYNC = "${{ matrix.docs-group && '--group docs' || '' }}"

_FLOOR_LINE = re.compile(rf"^{FLOOR} :?= (\S+)$", re.MULTILINE)
_VERSIONS_LINE = re.compile(r"^PYTHON_VERSIONS :?= (.*)$", re.MULTILINE)
# The value ends where the shell word does: test-versions' command ends in `;`.
_APPLIED = re.compile(r"--cov-fail-under=([^\s;]*)")
_STRAY_FLOOR = re.compile(rf"--cov-fail-under(?!={re.escape(f'$({FLOOR})')})")
_CLASSIFIER = re.compile(r"^Programming Language :: Python :: (3\.\d+)$")
# test-versions' docs-group switch, as make -n prints it: `[ "$v" = 3.11 ] || echo --group docs`.
_DOCS_SKIP = re.compile(r'\[ "\$v" = (?P<version>[\d.]+) \] \|\| echo --group docs')
_FLOOR_SPEC = re.compile(r"^>=\s*(?P<version>\d+\.\d+)$")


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


def replaced(text: str, old: str, new: str) -> str:
    """Return ``text`` with ``old`` replaced, failing unless the real file holds it exactly once."""
    assert text.count(old) == 1, f"planted case needs {old!r} once in the real file"
    return text.replace(old, new)


# The Makefile, through make.


def make(makefile: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    """Return the output of ``make -f <makefile> <args>``, run beside the makefile.

    Only ``PATH`` and ``LC_ALL=C`` reach make, so neither an outer make's ``MAKEFLAGS`` and
    ``MAKELEVEL`` (a run under ``make test`` sets them) nor the user's variables change what it
    prints. Fails on an exit status outside ``ok``.
    """
    result = subprocess.run(  # noqa: S603 -- make with test-owned arguments
        ["make", "-f", makefile.name, *args],  # noqa: S607 -- the make on PATH, as `make test` uses
        cwd=makefile.parent,
        env={"PATH": os.environ["PATH"], "LC_ALL": "C"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in ok, (
        f"make {' '.join(args)} exited {result.returncode}: {result.stderr}"
    )
    return result.stdout


def database(makefile: Path) -> str:
    """Return the database ``make -p -q`` prints; its exit status 1 only says ``test`` is out of date."""
    return make(makefile, "-p", "-q", "test", ok=(0, 1))


def defined_floor(data: str) -> str | None:
    """Return the global ``COVERAGE_FLOOR``'s value in a make database, or None without one.

    A target-specific value doesn't match: make 4 prints it after its target and a colon,
    make 3.81 after a comment marker.
    """
    floors = _FLOOR_LINE.findall(data)
    assert len(floors) <= 1, f"the make database holds {len(floors)} global {FLOOR} lines"
    return floors[0] if floors else None


def applied_floors(makefile: Path, target: str) -> list[str]:
    """Return the ``--cov-fail-under`` value each pytest command of ``make -n <target>`` gives.

    A command without the argument gives the empty string, as does one whose floor expands to
    nothing.
    """
    commands = [line for line in make(makefile, "-n", target).splitlines() if "pytest" in line]
    return [match[1] if (match := _APPLIED.search(line)) else "" for line in commands] or [""]


def stray_floors(text: str, source: str) -> list[str]:
    """Name each line of ``text`` holding a ``--cov-fail-under`` other than the floor's."""
    return [f"{source}: {line.strip()}" for line in text.splitlines() if _STRAY_FLOOR.search(line)]


def makefile_problems(makefile: Path) -> list[str]:
    """Return what keeps the Makefile from applying its one floor in each target that runs pytest."""
    data = database(makefile)
    floor = defined_floor(data)
    problems = [] if floor else [f"the Makefile defines no {FLOOR}"]
    for target in TARGETS:
        values = applied_floors(makefile, target)
        if "" in values:
            problems.append(f"make {target}'s pytest command does not apply {FLOOR_ARG}")
        elif floor:
            problems += [
                f"make {target} applies {value}, not the floor {floor}"
                for value in dict.fromkeys(values)
                if value != floor
            ]
    return problems + stray_floors(data, "Makefile")


def python_versions(makefile: Path) -> list[str]:
    """Return the Pythons ``PYTHON_VERSIONS`` lists, read from the make database."""
    found = _VERSIONS_LINE.findall(database(makefile))
    assert len(found) == 1, f"expected one PYTHON_VERSIONS line in the make database, found {found}"
    return found[0].split()


def docs_skip_problems(makefile: Path, pyproject: str) -> list[str]:
    """Return how test-versions' docs-group skip differs from the group's Python floor."""
    spec = tomllib.loads(pyproject)["tool"]["uv"]["dependency-groups"]["docs"]["requires-python"]
    floor = _FLOOR_SPEC.match(spec)
    if floor is None:
        return [f"the docs group's requires-python {spec!r} isn't a >= floor"]
    below = [v for v in python_versions(makefile) if version_key(v) < version_key(floor["version"])]
    skipped = [m["version"] for m in _DOCS_SKIP.finditer(make(makefile, "-n", "test-versions"))]
    if skipped != below:
        return [f"test-versions skips the docs group on {skipped}, its floor rules out {below}"]
    return []


# ci.yml, through PyYAML.


def mapping(node: object, where: str) -> dict[object, object]:
    """Return ``node`` as a mapping, failing naming ``where`` when it is something else."""
    assert isinstance(node, dict), f"ci.yml: {where} is not a mapping"
    return cast("dict[object, object]", node)


def sequence(node: object, where: str) -> list[object]:
    """Return ``node`` as a list, failing naming ``where`` when it is something else."""
    assert isinstance(node, list), f"ci.yml: {where} is not a list"
    return cast("list[object]", node)


def at(node: object, path: str) -> object:
    """Return the value at the dot-separated ``path`` of keys, failing naming the first missing one."""
    walked: list[str] = []
    for key in path.split("."):
        table = mapping(node, ".".join(walked) or "the document")
        walked.append(key)
        assert key in table, f"ci.yml has no {'.'.join(walked)}"
        node = table[key]
    return node


def strings(node: object) -> Iterator[str]:
    """Yield every string in a loaded YAML document, keys included."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in cast("dict[object, object]", node).items():
            yield from strings(key)
            yield from strings(value)
    elif isinstance(node, list):
        for item in cast("list[object]", node):
            yield from strings(item)


def job_steps_of_test(document: object) -> list[dict[object, object]]:
    """Return the test job's steps."""
    steps = sequence(at(document, "jobs.test.steps"), "jobs.test.steps")
    return [mapping(step, "a jobs.test step") for step in steps]


def ci_problems(document: object, legs: tuple[str, str] = LEGS) -> list[str]:
    """Return what keeps ci.yml's test job from running make test on each of ``legs``."""
    problems = stray_floors("\n".join(strings(document)), "ci.yml")
    matrix = mapping(at(document, "jobs.test.strategy.matrix"), "jobs.test.strategy.matrix")
    found = {str(leg) for leg in sequence(matrix.get("python-version", []), "the matrix's legs")}
    problems += [
        f"the test job's matrix has no Python {leg} leg" for leg in legs if leg not in found
    ]
    # The matrix has the one axis, so any exclude drops a leg the list above still names.
    if "exclude" in matrix:
        problems.append("the test job's matrix excludes a leg")
    runs = [
        step
        for step in job_steps_of_test(document)
        if str(step.get("run", "")).strip() == MAKE_TEST
    ]
    if not runs:
        problems.append("the test job runs no make test step")
    elif all("if" in step for step in runs):
        problems.append("the test job's make test step runs only under a condition")
    return problems


def docs_group_problems(document: object, highest: str = LEGS[-1]) -> list[str]:
    """Return what keeps ci.yml's test job from syncing the docs group on its ``highest`` leg."""
    matrix = mapping(at(document, "jobs.test.strategy.matrix"), "jobs.test.strategy.matrix")
    items = [
        mapping(item, "a matrix include") for item in sequence(matrix.get("include", []), "include")
    ]
    problems: list[str] = []
    if not any(
        str(item.get("python-version")) == highest and item.get("docs-group") is True
        for item in items
    ):
        problems.append(f"the test job's matrix doesn't give the {highest} leg the docs group")
    syncs = [str(step.get("run", "")) for step in job_steps_of_test(document)]
    if not any("uv sync" in run and DOCS_SYNC in run for run in syncs):
        problems.append("the test job's sync doesn't take the docs group the matrix gives")
    return problems


def no_coverage_problems(document: object, highest: str = LEGS[-1]) -> list[str]:
    """Return how ci.yml's test job gives its ``highest`` leg ``no-coverage``, dropping the floor.

    An include item adds its keys to the legs it names, or to every leg when it names no
    ``python-version``.
    """
    matrix = mapping(at(document, "jobs.test.strategy.matrix"), "jobs.test.strategy.matrix")
    if NO_COVERAGE in matrix:
        return [f"the test job's matrix makes {NO_COVERAGE} an axis"]
    items = [
        mapping(item, "a matrix include") for item in sequence(matrix.get("include", []), "include")
    ]
    if any(
        item.get(NO_COVERAGE) and str(item.get("python-version", highest)) == highest
        for item in items
    ):
        return [f"the test job's matrix gives the {highest} leg {NO_COVERAGE}"]
    return []


def check_needs(document: object) -> set[str]:
    """Return the jobs ci.yml's ``check`` job needs."""
    needs = at(document, "jobs.check.needs")
    return {needs} if isinstance(needs, str) else {str(job) for job in sequence(needs, "needs")}


# The real files and their planted copies.


@pytest.fixture(scope="module")
def ci_text() -> str:
    return CI.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def ci(ci_text: str) -> object:
    return yaml.safe_load(ci_text)


@pytest.fixture(scope="module")
def floor() -> str:
    found = defined_floor(database(MAKEFILE))
    assert found, f"the Makefile defines no {FLOOR}"
    return found


class PlantMakefile:
    """Write edited copies of the real Makefile to one path, for make to read."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.text = MAKEFILE.read_text(encoding="utf-8")

    def replace(self, old: str, new: str) -> Path:
        """Write the copy with ``old``, which the real file holds once, replaced by ``new``."""
        self.path.write_text(replaced(self.text, old, new), encoding="utf-8")
        return self.path

    def append(self, line: str) -> Path:
        """Write the copy with ``line`` added at its end."""
        self.path.write_text(f"{self.text}\n{line}\n", encoding="utf-8")
        return self.path


@pytest.fixture
def plant_makefile(tmp_path: Path) -> PlantMakefile:
    return PlantMakefile(tmp_path / "Makefile")


def not_applied(target: str) -> str:
    return f"make {target}'s pytest command does not apply {FLOOR_ARG}"


# The real files.


@posix_shell
def test_makefile_defines_and_applies_the_floor_once() -> None:
    assert makefile_problems(MAKEFILE) == []


def test_ci_runs_make_test_on_both_legs(ci: object) -> None:
    assert ci_problems(ci) == []


def test_ci_syncs_the_docs_group_on_the_highest_leg(ci: object) -> None:
    assert docs_group_problems(ci) == []


def test_ci_keeps_coverage_on_the_highest_leg(ci: object) -> None:
    assert no_coverage_problems(ci) == []


@posix_shell
def test_an_empty_coverage_args_drops_coverage_from_make_test() -> None:
    (command,) = make(MAKEFILE, "-n", "test", "COVERAGE_ARGS=").splitlines()

    assert shlex.split(command) == ["pytest", "-m", "not integration"]


def test_check_does_not_need_the_wider_job(ci: object) -> None:
    needs = check_needs(ci)

    assert "test" in needs
    assert "wider" not in needs


@posix_shell
def test_make_test_versions_runs_each_supported_python() -> None:
    supported = supported_pythons(PYPROJECT.read_text(encoding="utf-8"))

    assert supported
    assert python_versions(MAKEFILE) == supported


@posix_shell
def test_make_test_versions_skips_the_docs_group_only_below_its_floor() -> None:
    assert docs_skip_problems(MAKEFILE, PYPROJECT.read_text(encoding="utf-8")) == []


# Planted Makefiles.


@posix_shell
def test_flags_a_target_specific_floor(plant_makefile: PlantMakefile, floor: str) -> None:
    planted = plant_makefile.append(f"test: {FLOOR} := 0")
    assert makefile_problems(planted) == [f"make test applies 0, not the floor {floor}"]


@posix_shell
def test_flags_the_floor_reassigned_after_a_variable_took_it(
    plant_makefile: PlantMakefile, floor: str
) -> None:
    plant_makefile.text = replaced(plant_makefile.text, "COVERAGE_ARGS = ", "COVERAGE_ARGS := ")
    (args_line,) = [
        line for line in plant_makefile.text.splitlines() if line.startswith("COVERAGE_ARGS := ")
    ]
    planted = plant_makefile.append(f"{FLOOR} := 80")
    assert makefile_problems(planted) == [
        f"make test applies {floor}, not the floor 80",
        f"make test-versions applies {floor}, not the floor 80",
        f"Makefile: {args_line.replace(FLOOR_ARG, f'--cov-fail-under={floor}')}",
    ]


@posix_shell
def test_accepts_a_later_reassignment_every_recipe_applies(plant_makefile: PlantMakefile) -> None:
    planted = plant_makefile.append(f"{FLOOR} := 80")
    assert makefile_problems(planted) == []


@posix_shell
def test_flags_the_floor_not_assigned(plant_makefile: PlantMakefile, floor: str) -> None:
    planted = plant_makefile.replace(f"{FLOOR} := {floor}\n", "")
    assert makefile_problems(planted) == [
        f"the Makefile defines no {FLOOR}",
        not_applied("test"),
        not_applied("test-versions"),
    ]


@posix_shell
def test_flags_the_carrying_variable_losing_the_argument(plant_makefile: PlantMakefile) -> None:
    planted = plant_makefile.replace(FLOOR_ARG, "--cov")
    assert makefile_problems(planted) == [not_applied("test"), not_applied("test-versions")]


@posix_shell
def test_flags_make_test_no_longer_reaching_the_argument(plant_makefile: PlantMakefile) -> None:
    planted = plant_makefile.replace(TEST_COMMAND, '\tpytest -m "not integration" --cov\n')
    assert makefile_problems(planted) == [not_applied("test")]


@posix_shell
def test_flags_a_second_pytest_command_without_the_argument(plant_makefile: PlantMakefile) -> None:
    planted = plant_makefile.replace(TEST_COMMAND, f"\tpytest -m unit\n{TEST_COMMAND}")
    assert makefile_problems(planted) == [not_applied("test")]


@posix_shell
def test_accepts_the_argument_written_directly(plant_makefile: PlantMakefile) -> None:
    planted = plant_makefile.replace(TEST_COMMAND, f'\tpytest -m "not integration" {FLOOR_ARG}\n')
    assert makefile_problems(planted) == []


@posix_shell
@pytest.mark.parametrize("argument", ["--cov-fail-under=90", "--cov-fail-under 90"])
def test_flags_a_literal_value_in_the_makefile(
    plant_makefile: PlantMakefile, argument: str
) -> None:
    planted = plant_makefile.append(f"SLOW_ARGS = {argument}")
    assert makefile_problems(planted) == [f"Makefile: SLOW_ARGS = {argument}"]


@posix_shell
def test_flags_a_docs_floor_the_makefile_doesnt_follow() -> None:
    pyproject = replaced(
        PYPROJECT.read_text(encoding="utf-8"),
        'docs = { requires-python = ">=3.12" }',
        'docs = { requires-python = ">=3.13" }',
    )

    assert docs_skip_problems(MAKEFILE, pyproject) == [
        "test-versions skips the docs group on ['3.11'], its floor rules out ['3.11', '3.12']"
    ]


# Planted classifiers.


def classifier(version: str) -> str:
    return f'    "Programming Language :: Python :: {version}",\n'


def test_flags_ci_legs_behind_a_newer_highest_python(ci: object) -> None:
    lowest, highest = LEGS
    newer = f"3.{version_key(highest)[1] + 1}"
    pyproject = replaced(
        PYPROJECT.read_text(encoding="utf-8"),
        classifier(highest),
        classifier(highest) + classifier(newer),
    )
    legs = ci_legs(pyproject)

    assert legs == (lowest, newer)
    assert ci_problems(ci, legs) == [f"the test job's matrix has no Python {newer} leg"]
    assert docs_group_problems(ci, legs[-1]) == [
        f"the test job's matrix doesn't give the {newer} leg the docs group"
    ]


def test_flags_ci_legs_still_on_a_dropped_lowest_python(ci: object) -> None:
    lowest = LEGS[0]
    pyproject = replaced(PYPROJECT.read_text(encoding="utf-8"), classifier(lowest), "")
    legs = ci_legs(pyproject)

    assert legs[0] != lowest
    assert ci_problems(ci, legs) == [f"the test job's matrix has no Python {legs[0]} leg"]


# Planted ci.yml copies, each edit landing on text the real file holds once.

MATRIX_LEGS = "python-version: [{}]"
RUN_MAKE_TEST = f"      - run: {MAKE_TEST}\n"
HIGHEST_ITEM = f'          - python-version: "{LEGS[-1]}"\n            docs-group: true\n'
LOWEST_ITEM = f'          - python-version: "{LEGS[0]}"\n            {NO_COVERAGE}: true\n'
CONDITION = "if: matrix.python-version == '3.14'"


def legs_line(legs: tuple[str, ...]) -> str:
    return MATRIX_LEGS.format(", ".join(f'"{leg}"' for leg in legs))


def test_flags_a_planted_wider_need(ci_text: str) -> None:
    planted = yaml.safe_load(replaced(ci_text, "needs: [lint,", "needs: [wider, lint,"))
    assert "wider" in check_needs(planted)


@pytest.mark.parametrize("dropped", LEGS)
def test_flags_a_dropped_leg(ci_text: str, dropped: str) -> None:
    kept = tuple(leg for leg in LEGS if leg != dropped)
    planted = yaml.safe_load(replaced(ci_text, legs_line(LEGS), legs_line(kept)))
    assert ci_problems(planted) == [f"the test job's matrix has no Python {dropped} leg"]


def test_flags_the_test_job_no_longer_running_make_test(ci_text: str) -> None:
    planted = yaml.safe_load(
        replaced(ci_text, RUN_MAKE_TEST, '      - run: pytest -m "not integration"\n')
    )
    assert ci_problems(planted) == ["the test job runs no make test step"]


@pytest.mark.parametrize(
    "step",
    [
        pytest.param(f"      - run: {MAKE_TEST}\n        {CONDITION}\n", id="condition-after-run"),
        pytest.param(f"      - {CONDITION}\n        run: {MAKE_TEST}\n", id="condition-first"),
    ],
)
def test_flags_make_test_on_one_leg_only(ci_text: str, step: str) -> None:
    planted = yaml.safe_load(replaced(ci_text, RUN_MAKE_TEST, step))
    assert ci_problems(planted) == ["the test job's make test step runs only under a condition"]


def test_flags_a_leg_excluded_from_the_matrix(ci_text: str) -> None:
    excluded = f'{legs_line(LEGS)}\n        exclude:\n          - python-version: "{LEGS[-1]}"'
    planted = yaml.safe_load(replaced(ci_text, legs_line(LEGS), excluded))
    assert ci_problems(planted) == ["the test job's matrix excludes a leg"]


def test_flags_a_literal_value_in_the_workflow(ci_text: str) -> None:
    step = "pytest --cov --cov-fail-under=90"
    planted = yaml.safe_load(
        replaced(ci_text, RUN_MAKE_TEST, f"{RUN_MAKE_TEST}      - run: {step}\n")
    )
    assert ci_problems(planted) == [f"ci.yml: {step}"]


def test_flags_the_highest_leg_without_the_docs_group(ci_text: str) -> None:
    planted = yaml.safe_load(replaced(ci_text, "docs-group: true", "other: true"))
    assert docs_group_problems(planted) == [
        f"the test job's matrix doesn't give the {LEGS[-1]} leg the docs group"
    ]


def test_accepts_the_docs_group_anywhere_in_the_highest_item(ci_text: str) -> None:
    moved = (
        "          - docs-group: true\n"
        "            # a comment\n"
        "            other: true\n"
        f'            python-version: "{LEGS[-1]}"\n'
    )
    planted = yaml.safe_load(replaced(ci_text, HIGHEST_ITEM, moved))
    assert docs_group_problems(planted) == []


def test_flags_the_docs_group_given_to_another_item(ci_text: str) -> None:
    other = (
        f'          - python-version: "{LEGS[-1]}"\n'
        '          - python-version: "3.13"\n'
        "            docs-group: true\n"
    )
    planted = yaml.safe_load(replaced(ci_text, HIGHEST_ITEM, other))
    assert docs_group_problems(planted) == [
        f"the test job's matrix doesn't give the {LEGS[-1]} leg the docs group"
    ]


def test_flags_a_sync_that_ignores_the_docs_group(ci_text: str) -> None:
    planted = yaml.safe_load(replaced(ci_text, f" {DOCS_SYNC}", ""))
    assert docs_group_problems(planted) == [
        "the test job's sync doesn't take the docs group the matrix gives"
    ]


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        pytest.param(
            f'          - python-version: "{LEGS[-1]}"\n            {NO_COVERAGE}: true\n',
            f"the test job's matrix gives the {LEGS[-1]} leg {NO_COVERAGE}",
            id="highest-item",
        ),
        pytest.param(
            f"          - {NO_COVERAGE}: true\n",
            f"the test job's matrix gives the {LEGS[-1]} leg {NO_COVERAGE}",
            id="every-leg-item",
        ),
    ],
)
def test_flags_the_highest_leg_dropping_coverage(ci_text: str, item: str, problem: str) -> None:
    planted = yaml.safe_load(replaced(ci_text, LOWEST_ITEM, item))
    assert no_coverage_problems(planted) == [problem]


def test_flags_no_coverage_as_an_axis(ci_text: str) -> None:
    axis = f"{legs_line(LEGS)}\n        {NO_COVERAGE}: [true]"
    planted = yaml.safe_load(replaced(ci_text, legs_line(LEGS), axis))
    assert no_coverage_problems(planted) == [f"the test job's matrix makes {NO_COVERAGE} an axis"]
