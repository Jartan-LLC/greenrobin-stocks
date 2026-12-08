"""Every read case of ``reads_success``'s case modules run offline, on 200 answers and on 400s.

Each run is a child ``python -m pytest -m integration`` of ``test_read`` alone, through
``run_offline``, with verbose reporting, on a scenario that is also loaded as a plugin: the
success run on ``reads_success``'s generic page, the refused run on ``reads_refused``'s 400
with a planted body. Whatever each case's outcome, every request is a GET, no never-call
method of those modules is called at any depth, every case reports a line, and the whole
output holds no planted value.
The assertions name those modules' cases and entries only.
"""

import json
from collections import Counter
from dataclasses import dataclass
from types import ModuleType

import pytest

from tests.integration.offline import OfflineRun, run_offline
from tests.integration.scenarios import reads_refused, reads_success

pytestmark = pytest.mark.unit

READS = ["tests/integration/test_live.py::test_read", "-v", "-rA", "-l", "--tb=long"]
CASES = reads_success.REGISTRY.cases
NEVER_CALL = {entry.method for entry in reads_success.REGISTRY.never_call}


@dataclass(frozen=True)
class ReadsRun:
    """A child run of the read cases, with the public methods its call phases called."""

    run: OfflineRun
    methods: list[tuple[str, int]]
    tokens_exist: bool


def run_reads(scenario: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> ReadsRun:
    tmp_path = tmp_path_factory.mktemp(scenario.__name__.rpartition(".")[2])
    run = run_offline(
        scenario=scenario.__name__, selection=READS, plugins=[scenario.__name__], tmp_path=tmp_path
    )
    methods_file = tmp_path / reads_success.METHODS_FILE
    recorded: list[list[str | int]] = (
        json.loads(methods_file.read_text(encoding="utf-8")) if methods_file.exists() else []
    )
    methods = [(str(name), int(depth)) for name, depth in recorded]
    return ReadsRun(run, methods, (tmp_path / "home" / ".tokens").exists())


@pytest.fixture(scope="module")
def success_run(tmp_path_factory: pytest.TempPathFactory) -> ReadsRun:
    return run_reads(reads_success, tmp_path_factory)


@pytest.fixture(scope="module")
def refused_run(tmp_path_factory: pytest.TempPathFactory) -> ReadsRun:
    return run_reads(reads_refused, tmp_path_factory)


@pytest.fixture(params=["success_run", "refused_run"])
def reads(request: pytest.FixtureRequest) -> ReadsRun:
    return request.getfixturevalue(request.param)


def test_the_run_ends_by_its_items_not_a_stop(reads: ReadsRun) -> None:
    assert reads.run.exit_code in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED), (
        reads.run.output
    )


def test_every_request_is_a_get(reads: ReadsRun) -> None:
    methods = [method for method, _url in reads.run.requests]

    assert methods, reads.run.output
    assert [m for m in methods if m != "GET"] == []


def test_no_never_call_method_is_called_at_any_depth(reads: ReadsRun) -> None:
    assert NEVER_CALL
    assert reads.methods, reads.run.output
    assert [(name, depth) for name, depth in reads.methods if name in NEVER_CALL] == []


def test_each_case_without_a_source_calls_its_method_exactly_once(reads: ReadsRun) -> None:
    calls = Counter(name for name, depth in reads.methods if depth == 0)

    unsourced = [case.method for case in CASES if case.source is None]
    assert {method: calls[method] for method in unsourced} == dict.fromkeys(unsourced, 1)


def test_each_case_calls_its_method_at_most_once(reads: ReadsRun) -> None:
    calls = Counter(name for name, depth in reads.methods if depth == 0)

    assert [case.method for case in CASES if calls[case.method] > 1] == []


def test_each_case_reports_a_line(reads: ReadsRun) -> None:
    lines = reads.run.output.splitlines()

    silent = [c.method for c in CASES if not any(ln.startswith(f"{c.method}:") for ln in lines)]
    assert silent == [], reads.run.output


def test_the_output_holds_no_planted_value(reads: ReadsRun) -> None:
    assert [value for value in reads_success.PLANTED if value in reads.run.output] == []


def test_the_run_stays_offline(reads: ReadsRun) -> None:
    assert "OfflineGuardError" not in reads.run.output
    assert not reads.tokens_exist


def test_refused_reads_report_their_type_and_status(refused_run: ReadsRun) -> None:
    lines = refused_run.run.output.splitlines()

    assert any(line.endswith("RequestRefusedError 400") for line in lines), refused_run.run.output
