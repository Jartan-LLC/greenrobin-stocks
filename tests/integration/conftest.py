"""The live run's pytest wiring: its fixtures, ``test_read``'s cases and the report scrubbing.

The run logs in once, through the run configuration's client source, before the first item
that needs the client; a session that can't be renewed, or any other login failure, stops
the run before any case. Every integration-marked item's report holds report terms only:
its captured output and log records go, a failure reads as its failure line, and its
warnings are ignored, so the warnings summary can't quote a value. Unmarked items keep
pytest's own report. This file adds no option and no hook spec; run configuration comes
from ``-p`` plugins (``tests.integration.live_run``).
"""

import io
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from typing import Protocol, cast

import httpx2
import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from tests.conftest import HttpMock
from tests.harness import FakeClock, build_client
from tests.integration import live_run
from tests.integration.final_gate.gate import Gate
from tests.integration.live_login import SETUP_MESSAGE, SessionStop
from tests.integration.live_run import CaseRunner, RunConfig
from tests.integration.report import failure_line

_LIVE_MODULE = "tests.integration.test_live"


@pytest.fixture(scope="session")
def run_config(pytestconfig: pytest.Config) -> RunConfig:
    """The run's configuration: a ``-p`` plugin's, or the live defaults."""
    return live_run.run_config(pytestconfig)


def _log_in(config: RunConfig) -> Client | str:
    try:
        return config.client_source()
    except (SessionStop, FullLoginRequiredError):
        return SETUP_MESSAGE
    except Exception as exc:
        return failure_line("login", exc)


@pytest.fixture(scope="session")
def run_client(run_config: RunConfig) -> Iterator[Client]:
    """The run's one logged-in client; the run stops instead when the login fails."""
    client = _log_in(run_config)
    if isinstance(client, str):
        live_run.stop(client)
    try:
        yield client
    finally:
        client.close()


@pytest.fixture(scope="session")
def case_runner(run_config: RunConfig, run_client: Client) -> CaseRunner:
    """The runner of the run's cases on its client."""
    return CaseRunner(run_config.registry, run_client)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Give ``test_read`` one item per read case of the run, its id the case's method."""
    if metafunc.function.__module__ != _LIVE_MODULE or metafunc.function.__name__ != "test_read":
        return
    cases = live_run.run_config(metafunc.config).registry.cases
    metafunc.parametrize("case", cases, ids=[case.method for case in cases])


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Ignore every warning an integration item raises."""
    for item in items:
        if item.get_closest_marker("integration") is not None:
            item.add_marker(pytest.mark.filterwarnings("ignore"))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Scrub an integration item's report to report terms."""
    report = yield
    live_run.scrub_report(item, call, report)
    return report


class TerminalInput(io.StringIO):
    """Scripted input that reports itself a terminal, as the owner's would be."""

    def isatty(self) -> bool:
        """Report a terminal."""
        return True


@dataclass(frozen=True)
class FinalGateSetup:
    """The final-gate tool's collaborators offline: its gate, client, input, output and clock."""

    gate: Gate
    client: Client
    stdin: io.StringIO
    stdout: io.StringIO
    clock: FakeClock


class FinalGateFactory(Protocol):
    """Builds a ``FinalGateSetup`` whose input holds ``answers``, a terminal unless told not."""

    def __call__(self, answers: str = "", *, terminal: bool = True) -> FinalGateSetup:
        """Build the collaborators."""
        ...


@pytest.fixture
def final_gate_setup(http: HttpMock) -> Iterator[FinalGateFactory]:
    """Build the tool's collaborators on the suite mock, every request through the gate.

    The factory takes the scripted answer lines and whether the input reports itself a
    terminal; the client is the harness client whose handler is ``gate.guard(http.handle)``,
    so ``http`` records only what the gate let out.
    """
    clients: list[Client] = []

    def make(answers: str = "", *, terminal: bool = True) -> FinalGateSetup:
        stdin = TerminalInput(answers) if terminal else io.StringIO(answers)
        stdout = io.StringIO()
        gate = Gate(stdin, stdout)
        clock = FakeClock()
        client = build_client(Client, handler=gate.guard(http.handle), clock=clock)
        clients.append(client)
        return FinalGateSetup(gate, client, stdin, stdout, clock)

    yield make
    for client in clients:
        cast("httpx2.Client", client._state.http).close()
