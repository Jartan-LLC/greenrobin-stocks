"""Child runs of the live suite on the ``support_`` scenarios, each output scanned whole.

Each run is a separate ``python -m pytest -m integration`` from the checkout root, through
``run_offline``, with the suite's own options and verbose reporting. Its whole output must
hold none of its scenario's planted values, only the lines in report terms the run owns.
"""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from greenrobin_stocks._sessions import wire
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.offline import OfflineRun, run_offline
from tests.integration.scenarios import (
    support_login_failure,
    support_renewal_stop,
    support_sample,
    support_session_stop,
    support_summariser,
)
from tests.integration.setup_session import SETUP_COMMAND

pytestmark = pytest.mark.unit

READ = ["tests/integration/test_live.py::test_read"]
VERBOSE = ["-v", "-rA", "-l", "--tb=long"]

CHECK = ("GET", wire.CHECK_URL)
TOKEN = ("POST", wire.TOKEN_URL)


def planted_in(run: OfflineRun, planted: tuple[str, ...]) -> list[str]:
    return [value for value in planted if value in run.output]


def lines(run: OfflineRun) -> list[str]:
    return run.output.splitlines()


def requests_without_query(run: OfflineRun) -> list[tuple[str, str]]:
    return [(method, urlsplit(url)._replace(query="").geturl()) for method, url in run.requests]


def test_r1_passing_failing_and_skipped_lines_hold_report_terms_only(tmp_path: Path) -> None:
    # WHEN
    run = run_offline(
        scenario=support_sample.__name__, selection=[*READ, *VERBOSE], tmp_path=tmp_path
    )

    # THEN
    assert run.exit_code == 1, run.output
    expected = [
        "get_sample_model: fields symbol, price",
        "get_sample_list: 2 items; fields symbol, price",
        "get_sample_mapping: 2 entries; fields price",
        "get_sample_sourced: fields symbol",
        "get_sample_noisy: 1 items; fields symbol",
        "get_sample_empty: 0 items",
        "get_markets: RequestRefusedError 400",
        "get_sample_assertion: AssertionError no status",
        "get_sample_unreadable: UnreadableFieldError no status",
        "get_sample_unavailable: skipped: SampleUnavailableError",
        "get_sample_from_empty: skipped: nothing to read",
    ]
    assert [line for line in expected if line not in lines(run)] == []
    assert "FAILED tests/integration/test_live.py::test_read[get_markets]" in run.output
    assert planted_in(run, support_sample.PLANTED) == []
    assert "OfflineGuardError" not in run.output
    assert "Captured" not in run.output
    assert "warnings summary" not in run.output
    assert run.requests != []
    assert {method for method, _ in run.requests} == {"GET"}
    assert not (tmp_path / "home" / ".tokens").exists()


def test_r2_a_session_that_cant_be_renewed_stops_before_any_case(tmp_path: Path) -> None:
    run = run_offline(
        scenario=support_session_stop.__name__, selection=[*READ, *VERBOSE], tmp_path=tmp_path
    )

    assert run.exit_code == 2, run.output
    assert SETUP_MESSAGE in run.output
    assert SETUP_COMMAND in SETUP_MESSAGE
    assert f"{support_session_stop.CASE_METHOD}:" not in run.output
    assert requests_without_query(run) == [CHECK, TOKEN]
    assert planted_in(run, support_session_stop.PLANTED) == []
    # The live login read the file the scenario stored under the child's temporary HOME.
    assert (tmp_path / "home" / ".tokens" / "robinhood.session.json").is_file()


def test_r3_a_full_login_required_mid_run_ends_it_after_one_login(tmp_path: Path) -> None:
    run = run_offline(
        scenario=support_renewal_stop.__name__, selection=[*READ, *VERBOSE], tmp_path=tmp_path
    )

    assert run.exit_code == 2, run.output
    assert f"{support_renewal_stop.FIRST_METHOD}: 1 items" in lines(run)
    assert SETUP_MESSAGE in run.output
    assert f"{support_renewal_stop.REFUSED_METHOD}:" not in run.output
    assert f"{support_renewal_stop.AFTER_METHOD}:" not in run.output
    assert requests_without_query(run) == [CHECK]
    assert planted_in(run, support_renewal_stop.PLANTED) == []


def test_r4_another_login_failure_stops_with_its_failure_line(tmp_path: Path) -> None:
    run = run_offline(
        scenario=support_login_failure.__name__, selection=[*READ, *VERBOSE], tmp_path=tmp_path
    )

    assert run.exit_code == 2, run.output
    assert "login: RequestRefusedError 500" in run.output
    assert SETUP_MESSAGE not in run.output
    assert f"{support_login_failure.CASE_METHOD}:" not in run.output
    assert requests_without_query(run) == [CHECK]
    assert planted_in(run, support_login_failure.PLANTED) == []


def test_r5_a_plugins_summariser_leaves_skip_and_failure_lines_the_runs(tmp_path: Path) -> None:
    run = run_offline(
        scenario=support_summariser.__name__,
        selection=[*READ, *VERBOSE],
        plugins=[support_summariser.__name__],
        tmp_path=tmp_path,
    )

    assert run.exit_code == 1, run.output
    expected = [
        f"{support_summariser.PASSING_METHOD}: summarised",
        f"{support_summariser.SKIPPED_METHOD}: skipped: SummariserSkipError",
        f"{support_summariser.FAILING_METHOD}: RequestRefusedError 404",
    ]
    assert [line for line in expected if line not in lines(run)] == []
    assert f"{support_summariser.PASSING_METHOD}: 1 items" not in run.output
    assert planted_in(run, support_summariser.PLANTED) == []


def test_the_test_read_collects_one_item_per_case_its_id_the_method(tmp_path: Path) -> None:
    run = run_offline(
        scenario=support_sample.__name__,
        selection=[*READ, "--collect-only", "-q"],
        tmp_path=tmp_path,
    )

    assert run.exit_code == 0, run.output
    collected = [line for line in lines(run) if line.startswith("tests/")]
    assert collected == [
        f"tests/integration/test_live.py::test_read[{case.method}]"
        for case in support_sample.REGISTRY.cases
    ]
