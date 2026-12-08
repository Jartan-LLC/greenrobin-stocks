"""The live run: its configuration, the case runner, the lines it writes and its stops.

A run takes its client source, summariser and registry from ``config.stash[RUN_CONFIG]``,
which a plugin loaded with ``-p`` may set in its ``pytest_configure``; otherwise the defaults
are the live login, ``result_line`` and the collected registry. The runner calls each case at
most once per run, giving a source's value to the cases that read it. A case's noted lines
follow its summary line. Skip, failure and stop lines are the run's own, whatever the
summariser: a stop ends the run through ``pytest.exit`` with fixed text or a failure line,
never an exception's message.
"""

import tempfile
from collections.abc import Callable, Sized
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, NoReturn, cast

import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from tests.integration import live_login, report
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.registry import CaseContext, Noted, ReadCase, Registry, collect
from tests.integration.report import NOTHING_TO_READ, failure_line, skip_line


@dataclass(frozen=True)
class RunConfig:
    """What a live run logs in with, reports passing cases with, and runs.

    Attributes:
        client_source: Returns the run's logged-in client.
        summariser: Gives the line of a passing case from its method and value.
        registry: The read cases of the run.
    """

    client_source: Callable[[], Client]
    summariser: Callable[[str, object], str]
    registry: Registry


RUN_CONFIG: Final = pytest.StashKey[RunConfig]()
READ_TEST: Final = "test_read"
"""The live module's test with one item per read case, which reports its case's method."""
STOP_RETURNCODE: Final = pytest.ExitCode.INTERRUPTED


def default_run_config() -> RunConfig:
    """Return the live defaults: the live login, ``result_line`` and the collected registry."""
    return RunConfig(live_login.live_client, report.result_line, collect())


def run_config(config: pytest.Config) -> RunConfig:
    """Return the run's configuration, storing the defaults first when no plugin set one."""
    if RUN_CONFIG not in config.stash:
        config.stash[RUN_CONFIG] = default_run_config()
    return config.stash[RUN_CONFIG]


def emit(config: pytest.Config, line: str) -> None:
    """Write ``line`` through pytest's terminal reporter."""
    terminal = config.pluginmanager.get_plugin("terminalreporter")
    if terminal is not None:
        terminal.write_line(line)


def stop(message: str) -> NoReturn:
    """End the run with ``message``, fixed text or a failure line, and a non-zero exit."""
    pytest.exit(message, returncode=STOP_RETURNCODE)


@dataclass(frozen=True)
class Value:
    """A case returned ``value``, noting ``lines`` to print after its summary line."""

    value: object
    lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skipped:
    """A case was skipped for ``reason``: ``nothing to read`` or an exception class name."""

    reason: str


@dataclass(frozen=True)
class Raised:
    """A case, or the source it reads, raised ``error``."""

    error: Exception


CaseOutcome = Value | Skipped | Raised


class CaseRunner:
    """Runs a registry's cases on one client, each at most once per run."""

    def __init__(self, registry: Registry, client: Client) -> None:
        """Run the cases of ``registry`` on ``client``."""
        self._registry = registry
        self._client = client
        self._outcomes: dict[str, CaseOutcome] = {}

    def outcome(self, case: ReadCase) -> CaseOutcome:
        """Return the case's outcome, running it, and its source first, only once per run."""
        if case.method not in self._outcomes:
            self._outcomes[case.method] = self._run(case)
        return self._outcomes[case.method]

    def _run(self, case: ReadCase) -> CaseOutcome:
        source_value: object = None
        if case.source is not None:
            source = self.outcome(self._registry.case(case.source))
            if not isinstance(source, Value):
                return source
            if source.value is None or (isinstance(source.value, Sized) and not source.value):
                return Skipped(NOTHING_TO_READ)
            source_value = source.value
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                result = case.call(CaseContext(self._client, source_value, Path(tmp_dir)))
            except Exception as exc:
                if isinstance(exc, case.skip_on) and not isinstance(exc, FullLoginRequiredError):
                    return Skipped(type(exc).__name__)
                return Raised(exc)
        if isinstance(result, Noted):
            return Value(result.value, result.lines)
        return Value(result)


def run_case(config: pytest.Config, runner: CaseRunner, case: ReadCase) -> None:
    """Report a case: its summary and noted lines, its skip line and skip, or its failure or stop.

    Raises:
        Exception: What the case raised, for the run's report to give its failure line.
    """
    match runner.outcome(case):
        case Value(value, lines):
            emit(config, run_config(config).summariser(case.method, value))
            for line in lines:
                emit(config, line)
        case Skipped(reason):
            line = skip_line(case.method, reason)
            emit(config, line)
            pytest.skip(line)
        case Raised(error):
            if isinstance(error, FullLoginRequiredError):
                stop(SETUP_MESSAGE)
            raise error


def report_method(item: pytest.Item) -> str:
    """Return the method an integration item reports under.

    ``test_read`` reports its case's method; any other test, its name without ``test_``.
    """
    name = cast("str", getattr(item, "originalname", item.name))
    callspec: Any = getattr(item, "callspec", None)
    if name == READ_TEST and callspec is not None:
        return cast("ReadCase", callspec.params["case"]).method
    return name.removeprefix("test_")


def scrub_report(
    item: pytest.Item, call: pytest.CallInfo[None], test_report: pytest.TestReport
) -> None:
    """Keep an integration item's report to report terms; leave any other report as it is.

    Every captured section goes, and a failure's text becomes its failure line, which is
    also written to the terminal.
    """
    if item.get_closest_marker("integration") is None:
        return
    test_report.sections = []
    if not test_report.failed:
        return
    method = report_method(item)
    excinfo = call.excinfo
    line = f"{method}: failed" if excinfo is None else failure_line(method, excinfo.value)
    test_report.longrepr = line
    emit(item.config, line)
