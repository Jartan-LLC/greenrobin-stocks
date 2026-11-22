"""The drift check, offline: child runs with its plugin and selection, and its ``make`` target.

Each run is a separate ``python -m pytest -m integration`` from the checkout root, through
``run_offline``, loading the drift plugin as ``make drift-check`` does and selecting its
``SELECTION``. Its whole output must hold none of its scenario's planted values. The
``Makefile`` checks read the target's rule and recipe as text: no test runs the target, which
logs in to the owner's account. The sdist ships no ``Makefile`` and no ``.github/``, so the
checks that read them are skipped there.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from greenrobin_stocks._market_data._markets.urls import MARKETS
from tests.integration.drift_plugin import PLUGIN, SELECTION
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.live_run import STOP_RETURNCODE
from tests.integration.offline import OfflineRun, run_offline
from tests.integration.scenarios import drift, support_login_failure, support_session_stop
from tests.integration.setup_session import CHECKOUT_ROOT

pytestmark = pytest.mark.unit

TARGET = "drift-check"
RUN_SHEET = "tests/integration/final_gate_run_sheet.md"
HELP_PATTERN = re.compile(r"^[a-zA-Z_-]+:.*?## ")
MAKEFILE = CHECKOUT_ROOT / "Makefile"
WORKFLOWS = CHECKOUT_ROOT / ".github" / "workflows"
NEEDS_MAKEFILE = pytest.mark.skipif(not MAKEFILE.is_file(), reason="the sdist ships no Makefile")
NEEDS_WORKFLOWS = pytest.mark.skipif(not WORKFLOWS.is_dir(), reason="the sdist ships no .github/")

PASSING_LINES = [
    f"{drift.ROW_METHOD}: 1 items; not declared 2: leaf.badge, promo; not received 1: leaves",
    f"{drift.ROWS_METHOD}: 2 items; not declared 2: leaves.grade, tags; not received 1: leaf",
    f"{drift.BY_KEY_METHOD}: 2 entries; not declared 1: flavour; not received 0",
    f"{drift.PAIR_METHOD}: 1 items; not declared 1: row.memo; not received 1: leaf.kind",
    f"{drift.EMPTY_METHOD}: 0 items",
    f"{drift.COUNT_METHOD}: int",
    f"{drift.SKIPPED_METHOD}: skipped: DriftSkipError",
]
FAILING_LINE = f"{drift.FAILING_METHOD}: RequestRefusedError 400"
NO_READ_CLOSING = "drift-check: 0 passed, 0 skipped, 0 failed; 0 with fields listed"


def drift_run(scenario: str, *options: str, tmp_path: Path) -> OfflineRun:
    return run_offline(
        scenario=scenario, selection=(SELECTION, *options), plugins=(PLUGIN,), tmp_path=tmp_path
    )


def lines(run: OfflineRun) -> list[str]:
    return run.output.splitlines()


def missing(expected: list[str], run: OfflineRun) -> list[str]:
    return [line for line in expected if line not in lines(run)]


def planted_in(run: OfflineRun, planted: tuple[str, ...]) -> list[str]:
    return [value for value in planted if value in run.output]


def requests_without_query(run: OfflineRun) -> list[tuple[str, str]]:
    return [(method, urlsplit(url)._replace(query="").geturl()) for method, url in run.requests]


def assert_offline(run: OfflineRun, planted: tuple[str, ...]) -> None:
    assert planted_in(run, planted) == []
    assert "OfflineGuardError" not in run.output


def test_every_read_passing_or_skipped_prints_its_drift_line_and_exits_0(
    tmp_path: Path,
) -> None:
    run = drift_run(drift.__name__, *drift.PASS_RUN, tmp_path=tmp_path)

    assert run.exit_code == 0, run.output
    assert missing(PASSING_LINES, run) == []
    assert "drift-check: 6 passed, 1 skipped, 0 failed; 4 with fields listed" in lines(run)
    assert_offline(run, drift.PLANTED)
    assert run.requests == []
    # -v prints every item's node id: only test_read items ran, never refresh or uncovered.
    live_items = [line for line in lines(run) if "tests/integration/test_live.py::" in line]
    assert live_items != []
    assert [line for line in live_items if f"{SELECTION}[" not in line] == []
    assert not (tmp_path / "home" / ".tokens").exists()


def test_a_failing_read_prints_method_type_and_status_and_the_others_still_print(
    tmp_path: Path,
) -> None:
    run = drift_run(drift.__name__, *drift.FAIL_RUN, tmp_path=tmp_path)

    assert run.exit_code == 1, run.output
    assert FAILING_LINE in lines(run)
    assert missing(PASSING_LINES, run) == []
    assert "drift-check: 6 passed, 1 skipped, 1 failed; 4 with fields listed" in lines(run)
    assert_offline(run, drift.PLANTED)
    assert requests_without_query(run) == [("GET", MARKETS)]


def test_a_full_login_required_mid_run_stops_with_the_setup_message(tmp_path: Path) -> None:
    run = drift_run(drift.__name__, *drift.STOP_RUN, tmp_path=tmp_path)

    assert run.exit_code == STOP_RETURNCODE, run.output
    assert SETUP_MESSAGE in run.output
    assert PASSING_LINES[3] in lines(run)
    assert f"{drift.STOP_METHOD}:" not in run.output
    assert "drift-check: 1 passed, 0 skipped, 0 failed; 1 with fields listed" in lines(run)
    assert_offline(run, drift.PLANTED)
    assert run.requests == []


def test_a_session_that_cant_be_renewed_stops_before_any_read(tmp_path: Path) -> None:
    run = drift_run(support_session_stop.__name__, tmp_path=tmp_path)

    assert run.exit_code == STOP_RETURNCODE, run.output
    assert SETUP_MESSAGE in run.output
    assert NO_READ_CLOSING in lines(run)
    assert_offline(run, support_session_stop.PLANTED)


def test_another_login_failure_stops_with_the_login_line(tmp_path: Path) -> None:
    run = drift_run(support_login_failure.__name__, tmp_path=tmp_path)

    assert run.exit_code == STOP_RETURNCODE, run.output
    assert "login: RequestRefusedError 500" in run.output
    assert SETUP_MESSAGE not in run.output
    assert NO_READ_CLOSING in lines(run)
    assert_offline(run, support_login_failure.PLANTED)


def makefile_lines() -> list[str]:
    return MAKEFILE.read_text(encoding="utf-8").splitlines()


def rule_index(name: str) -> int:
    found = [i for i, line in enumerate(makefile_lines()) if line.startswith(f"{name}:")]
    assert len(found) == 1, found
    return found[0]


def recipe(name: str) -> list[str]:
    """The rule's recipe lines (tab-led), comment lines inside it skipped."""
    body: list[str] = []
    for line in makefile_lines()[rule_index(name) + 1 :]:
        if line.startswith("\t"):
            body.append(line)
        elif not line.startswith("#"):
            break
    return body


@NEEDS_MAKEFILE
def test_the_targets_rule_is_listed_by_help_and_its_text_points_to_the_run_sheet() -> None:
    rule = makefile_lines()[rule_index(TARGET)]

    assert HELP_PATTERN.match(rule), rule
    assert RUN_SHEET in rule.split("## ", 1)[1]
    assert (CHECKOUT_ROOT / RUN_SHEET).is_file()


@NEEDS_MAKEFILE
def test_the_recipe_runs_the_read_selection_alone_with_the_plugin_and_writes_nothing() -> None:
    assert len(recipe(TARGET)) == 1
    command = recipe(TARGET)[0]

    for part in (
        "PYTHONDONTWRITEBYTECODE=1",
        "python -m pytest",
        "-m integration",
        "-p no:cacheprovider",
        f"-p {PLUGIN}",
        SELECTION,
    ):
        assert part in command, part
    assert command.rstrip().endswith(SELECTION)
    assert "$(ARGS)" not in command
    assert "COVERAGE" not in command


@NEEDS_MAKEFILE
def test_only_the_phony_line_and_the_targets_own_lines_name_it() -> None:
    all_lines = makefile_lines()
    phony = [line for line in all_lines if line.startswith(".PHONY:")]
    assert len(phony) == 1
    assert TARGET in phony[0].split()
    own = {phony[0], all_lines[rule_index(TARGET)], *recipe(TARGET)}

    naming = [line for line in all_lines if TARGET in line or PLUGIN in line]

    assert set(naming) == own


@NEEDS_MAKEFILE
def test_check_runs_neither_the_drift_check_nor_the_live_tests() -> None:
    body = recipe("check")

    assert body != []
    assert [line for line in body if TARGET in line or "test-integration" in line] == []


@NEEDS_WORKFLOWS
def test_no_workflow_names_the_target_or_the_plugin() -> None:
    files = [path for path in WORKFLOWS.rglob("*") if path.is_file()]

    assert files != []
    named = [
        path.name
        for path in files
        if TARGET in (text := path.read_text(encoding="utf-8")) or "drift_plugin" in text
    ]
    assert named == []
