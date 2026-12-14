"""The live run's parts, in-process: the case runner, the defaults, the scrub and the guards.

The child runs (``test_live_offline``) prove the parts composed; these prove each rule once,
on this file's own cases and fake pytest objects.
"""

import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import Client, FullLoginRequiredError, RequestRefusedError
from tests.integration import live_login, live_run, offline, setup_session
from tests.integration.live_run import RUN_CONFIG, CaseRunner, Raised, RunConfig, Skipped, Value
from tests.integration.live_support import live_docstring, live_marker
from tests.integration.registry import CaseContext, Noted, ReadCase, Registry, collect
from tests.integration.report import NOTHING_TO_READ, result_line
from tests.integration.scenarios import support_sample

pytestmark = pytest.mark.unit

CLIENT = cast("Client", object())


class CaseSkipError(Exception):
    pass


def runner(*cases: ReadCase) -> CaseRunner:
    return CaseRunner(Registry(cases, ()), CLIENT)


def returning(value: object) -> Callable[[CaseContext], object]:
    return lambda _context: value


def raising(error: Exception) -> Callable[[CaseContext], object]:
    def call(_context: CaseContext) -> object:
        raise error

    return call


def test_a_source_runs_once_for_two_dependents_which_get_its_value() -> None:
    calls: list[str] = []

    def source(_context: CaseContext) -> list[str]:
        calls.append("source")
        return ["one"]

    seen: list[object] = []

    def dependent(context: CaseContext) -> int:
        seen.append(context.source_value)
        return 1

    cases = runner(
        ReadCase("get_source", source),
        ReadCase("get_first", dependent, source="get_source"),
        ReadCase("get_second", dependent, source="get_source"),
    )
    registry = cases._registry

    outcomes = [cases.outcome(registry.case(m)) for m in ("get_first", "get_second", "get_source")]

    assert outcomes == [Value(1), Value(1), Value(["one"])]
    assert calls == ["source"]
    assert seen == [["one"], ["one"]]


def test_a_skipped_or_raised_source_passes_its_outcome_to_its_dependents() -> None:
    error = RequestRefusedError(method="GET", url="https://api.robinhood.com/x/", status=503)
    never = raising(AssertionError("a dependent of a failed source never runs"))
    cases = runner(
        ReadCase("get_skipped", raising(CaseSkipError()), skip_on=(CaseSkipError,)),
        ReadCase("get_raised", raising(error)),
        ReadCase("get_after_skip", never, source="get_skipped"),
        ReadCase("get_after_raise", never, source="get_raised"),
    )

    assert cases.outcome(cases._registry.case("get_after_skip")) == Skipped("CaseSkipError")
    assert cases.outcome(cases._registry.case("get_after_raise")) == Raised(error)


@pytest.mark.parametrize("empty", [None, [], {}, ()])
def test_a_source_with_nothing_in_it_skips_its_dependent(empty: object) -> None:
    cases = runner(
        ReadCase("get_source", returning(empty)),
        ReadCase("get_dependent", raising(AssertionError("never runs")), source="get_source"),
    )

    assert cases.outcome(cases._registry.case("get_dependent")) == Skipped(NOTHING_TO_READ)


def test_a_skip_on_class_skips_by_its_name_and_any_other_exception_is_raised() -> None:
    other = ValueError("not in skip_on")
    cases = runner(
        ReadCase("get_skipped", raising(CaseSkipError()), skip_on=(CaseSkipError,)),
        ReadCase("get_raised", raising(other), skip_on=(CaseSkipError,)),
    )

    assert cases.outcome(cases._registry.case("get_skipped")) == Skipped("CaseSkipError")
    assert cases.outcome(cases._registry.case("get_raised")) == Raised(other)


def test_a_full_login_required_is_raised_even_when_skip_on_names_it() -> None:
    error = FullLoginRequiredError()
    case = ReadCase("get_x", raising(error), skip_on=(FullLoginRequiredError, Exception))

    assert runner(case).outcome(case) == Raised(error)


def test_a_noted_value_keeps_its_lines_and_its_dependents_get_the_value_alone() -> None:
    seen: list[object] = []

    def dependent(context: CaseContext) -> int:
        seen.append(context.source_value)
        return 1

    cases = runner(
        ReadCase("get_source", returning(Noted(["one"], ("get_source: noted",)))),
        ReadCase("get_dependent", dependent, source="get_source"),
    )

    assert cases.outcome(cases._registry.case("get_dependent")) == Value(1)
    assert cases.outcome(cases._registry.case("get_source")) == Value(
        ["one"], ("get_source: noted",)
    )
    assert seen == [["one"]]


def test_the_temporary_directory_exists_during_the_call_and_is_gone_after() -> None:
    during: list[tuple[Path, bool]] = []

    def call(context: CaseContext) -> int:
        (context.tmp_dir / "saved.pdf").write_bytes(b"%PDF")
        during.append((context.tmp_dir, context.tmp_dir.is_dir()))
        return len(list(context.tmp_dir.iterdir()))

    case = ReadCase("get_files", call)

    assert runner(case).outcome(case) == Value(1)
    [(tmp_dir, existed)] = during
    assert existed
    assert not tmp_dir.exists()


def test_the_default_run_config_is_the_live_login_result_line_and_the_collected_registry() -> None:
    config = live_run.default_run_config()

    assert config.client_source is live_login.live_client
    assert config.summariser is result_line
    assert config.registry == collect()


class FakeTerminal:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write_line(self, line: str) -> None:
        self.lines.append(line)


def fake_item(*, marked: bool, name: str, case: ReadCase | None = None) -> tuple[Any, FakeTerminal]:
    terminal = FakeTerminal()
    plugins = {"terminalreporter": terminal}
    config = SimpleNamespace(pluginmanager=SimpleNamespace(get_plugin=plugins.get))

    def get_closest_marker(marker: str) -> object:
        return object() if marked and marker == "integration" else None

    item = SimpleNamespace(
        name=name, originalname=name, config=config, get_closest_marker=get_closest_marker
    )
    if case is not None:
        item.callspec = SimpleNamespace(params={"case": case})
    return item, terminal


def fake_call(error: BaseException) -> Any:
    try:
        raise error
    except BaseException:
        return SimpleNamespace(excinfo=pytest.ExceptionInfo.from_current())


def failed_report() -> pytest.TestReport:
    return pytest.TestReport(
        "tests/x.py::test_read",
        ("tests/x.py", 1, "test_read"),
        {},
        "failed",
        "a long report quoting a value",
        "call",
        sections=[("Captured stdout call", "a captured value")],
    )


def test_scrub_report_leaves_an_unmarked_items_report_unchanged() -> None:
    item, terminal = fake_item(marked=False, name="test_unit")
    report = failed_report()

    live_run.scrub_report(item, fake_call(ValueError("x")), report)

    assert report.longrepr == "a long report quoting a value"
    assert report.sections == [("Captured stdout call", "a captured value")]
    assert terminal.lines == []


def test_scrub_report_gives_a_marked_failure_its_failure_line_and_no_sections() -> None:
    case = ReadCase("get_x", returning(None))
    item, terminal = fake_item(marked=True, name="test_read", case=case)
    report = failed_report()
    error = RequestRefusedError(method="GET", url="https://api.robinhood.com/x/", status=503)

    live_run.scrub_report(item, fake_call(error), report)

    assert report.longrepr == "get_x: RequestRefusedError 503"
    assert report.sections == []
    assert terminal.lines == ["get_x: RequestRefusedError 503"]


def test_scrub_report_names_any_other_marked_test_without_its_prefix() -> None:
    item, _ = fake_item(marked=True, name="test_refresh")
    report = failed_report()

    live_run.scrub_report(item, fake_call(AssertionError("compared value")), report)

    assert report.longrepr == "refresh: AssertionError no status"


def test_scrub_report_clears_a_marked_passing_reports_sections_only() -> None:
    item, terminal = fake_item(marked=True, name="test_read", case=ReadCase("get_x", returning(1)))
    report = pytest.TestReport(
        "tests/x.py::test_read",
        ("tests/x.py", 1, "test_read"),
        {},
        "passed",
        None,
        "call",
        sections=[("Captured log call", "a logged value")],
    )

    live_run.scrub_report(item, cast("Any", SimpleNamespace(excinfo=None)), report)

    assert (report.longrepr, report.sections, terminal.lines) == (None, [], [])


def test_run_case_writes_the_summary_line_then_the_lines_the_case_noted() -> None:
    case = ReadCase("get_x", returning(Noted([1, 2], ("get_x: first", "get_x: second"))))
    item, terminal = fake_item(marked=True, name="test_read", case=case)
    item.config.stash = pytest.Stash()
    item.config.stash[RUN_CONFIG] = RunConfig(lambda: CLIENT, result_line, Registry((case,), ()))

    live_run.run_case(item.config, runner(case), case)

    assert terminal.lines == ["get_x: 2 items", "get_x: first", "get_x: second"]


def test_the_entry_docstring_says_read_only_by_hand_how_to_run_and_the_setup() -> None:
    doc = live_docstring()

    assert "read-only" in doc
    assert "only by hand, never in CI" in doc
    assert "make test-integration\n" in doc
    assert "make test-integration ARGS='tests/integration/test_live.py::test_read'" in doc
    assert live_login.SETUP_COMMAND in doc
    assert live_login.SETUP_COMMAND in live_login.SETUP_MESSAGE


def test_the_entry_module_is_integration_marked() -> None:
    assert live_marker() == "pytest.mark.integration"


def fake_config() -> Any:
    return SimpleNamespace(stash=pytest.Stash())


def test_the_offline_plugin_refuses_a_run_without_a_scenario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(offline.SCENARIO_ENV, raising=False)
    handle_request = httpx2.HTTPTransport.handle_request

    with pytest.raises(pytest.UsageError, match=offline.SCENARIO_ENV):
        offline.pytest_configure(fake_config())

    assert httpx2.HTTPTransport.handle_request is handle_request


def test_the_offline_plugin_guards_the_network_the_live_login_and_env_then_undoes_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = tmp_path / "requests.json"
    monkeypatch.setenv(offline.SCENARIO_ENV, support_sample.__name__)
    monkeypatch.setenv(offline.REQUESTS_ENV, str(record))
    originals = (
        httpx2.HTTPTransport.handle_request,
        httpx2.AsyncHTTPTransport.handle_async_request,
        live_login.live_client,
        setup_session.read_env,
    )
    config = fake_config()

    offline.pytest_configure(config)
    try:
        with pytest.raises(offline.OfflineGuardError):
            live_login.live_client()
        with pytest.raises(offline.OfflineGuardError):
            setup_session.run_setup(
                Path(os.devnull),
                tmp_path / "s.json",
                lambda path: Client(session_path=path),
                sys.stdout,
            )
        with pytest.raises(offline.OfflineGuardError), httpx2.Client() as http_client:
            http_client.get("https://api.robinhood.com/")
        assert config.stash[live_run.RUN_CONFIG].registry is support_sample.REGISTRY
    finally:
        offline.pytest_unconfigure(config)

    assert (
        httpx2.HTTPTransport.handle_request,
        httpx2.AsyncHTTPTransport.handle_async_request,
        live_login.live_client,
        setup_session.read_env,
    ) == originals
    assert record.read_text(encoding="utf-8") == "[]"
