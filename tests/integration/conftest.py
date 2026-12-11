"""The integration tests' pytest wiring: the live run's, and the final gate's offline fixtures.

The live run's part is its fixtures, ``test_read``'s cases and the report scrubbing. The run
logs in once, through the run configuration's client source, before the first item
that needs the client; a session that can't be renewed, or any other login failure, stops
the run before any case. Every integration-marked item's report holds report terms only:
its captured output and log records go, a failure reads as its failure line, and its
warnings are ignored, so the warnings summary can't quote a value. Unmarked items keep
pytest's own report. This file adds no option and no hook spec; run configuration comes
from ``-p`` plugins (``tests.integration.live_run``).

The final gate's part is the two fixtures of its offline tests, ``final_gate_setup`` and
``final_gate_scenario``, imported from ``final_gate_offline`` so pytest finds them, and the
``replacements`` fixture of its safeguard mutation suite, imported from ``final_gate_reach``.
"""

from collections.abc import Generator, Iterator

import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from tests.integration import live_run

# The final gate's fixtures: pytest finds a conftest's fixtures among its attributes.
from tests.integration.final_gate_offline import (
    final_gate_scenario as final_gate_scenario,  # noqa: PLC0414 -- a fixture, re-exported
)
from tests.integration.final_gate_offline import (
    final_gate_setup as final_gate_setup,  # noqa: PLC0414 -- a fixture, re-exported
)
from tests.integration.final_gate_reach import (
    replacements as replacements,  # noqa: PLC0414 -- a fixture, re-exported
)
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


# The final gate's request check (``final_gate.gate.gated_http_client``) needs a caller-built
# HTTP client, which ``Client.close()`` leaves open, so none wraps this client. The read-only
# boundary is the registry's never-call list, the registry test that fails on a public
# ``Client`` method that is neither a case nor on that list, and the offline test that every
# read case sends GETs only.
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
    function = metafunc.function
    if function.__module__ != _LIVE_MODULE or function.__name__ != live_run.READ_TEST:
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
