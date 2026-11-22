"""The uncovered check offline: child runs N1 and N2 of ``test_uncovered`` on probe methods.

Each child run is a separate ``python -m pytest -m integration`` from the checkout root,
through ``run_offline``, selecting ``test_uncovered`` alone. The scenario sets probe methods
on ``Client`` in the child and keeps the real check's result to the probe names, so these
tests assert their own probes only, never ``Client``'s list.
"""

from pathlib import Path

import pytest

from tests.integration import test_live
from tests.integration.offline import OfflineRun, run_offline
from tests.integration.scenarios import uncovered_covered, uncovered_probe

pytestmark = pytest.mark.unit

UNCOVERED = ["tests/integration/test_live.py::test_uncovered", "-v", "-rA"]


def named_methods(run: OfflineRun) -> list[str]:
    return [line for line in run.output.splitlines() if line.startswith("uncovered: get_")]


def test_the_entry_docstring_names_the_uncovered_check_and_its_selection() -> None:
    doc = test_live.__doc__ or ""

    assert "make test-integration ARGS='tests/integration/test_live.py::test_uncovered'" in doc


def test_n1_a_method_on_neither_list_is_named_and_fails_the_check(tmp_path: Path) -> None:
    # WHEN
    run = run_offline(
        scenario=uncovered_probe.__name__,
        selection=UNCOVERED,
        plugins=[uncovered_probe.__name__],
        tmp_path=tmp_path,
    )

    # THEN only the probe with neither a case nor an entry is named
    assert run.exit_code == 1, run.output
    assert named_methods(run) == [f"uncovered: {uncovered_probe.UNCOVERED_PROBE}"]
    lines = run.output.splitlines()
    assert "uncovered: Failed no status" in lines
    assert "uncovered: none" not in lines
    assert run.requests == []


def test_n2_with_every_probe_covered_the_check_passes(tmp_path: Path) -> None:
    # WHEN
    run = run_offline(
        scenario=uncovered_covered.__name__,
        selection=UNCOVERED,
        plugins=[uncovered_covered.__name__],
        tmp_path=tmp_path,
    )

    # THEN
    assert run.exit_code == 0, run.output
    assert "uncovered: none" in run.output.splitlines()
    assert named_methods(run) == []
    assert run.requests == []
