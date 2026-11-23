"""The drift check's pytest plugin, which ``make drift-check`` and its tests load with ``-p``.

At session start it replaces the run's summariser with the drift report's, keeping the run's
client source and registry, and registers a recorder that counts each read item by its final
outcome. At session finish, last, it writes the closing count line and sets the exit: a
non-zero status is kept, and a run in which no read of a registered case ran exits non-zero.
The read, skip, failure and stop lines stay the live run's own. Importing this module does
nothing; it adds no option and no hook spec, and changes no other item.
"""

import dataclasses
from collections.abc import Collection
from typing import Final

import pytest

from tests.integration import live_run
from tests.integration.drift_report import Summariser, closing_line, final_outcome, run_exit
from tests.integration.live_run import RUN_CONFIG

PLUGIN: Final = "tests.integration.drift_plugin"
SELECTION: Final = f"tests/integration/test_live.py::{live_run.READ_TEST}"
RECORDER_NAME: Final = "drift-recorder"


def read_method(nodeid: str, methods: Collection[str]) -> str | None:
    """Return the method of a read item of a registered case, else ``None``.

    Args:
        nodeid: An item's node id.
        methods: The methods of the run's read cases.

    Returns:
        ``<method>`` for ``SELECTION[<method>]`` with ``<method>`` in ``methods``.
    """
    prefix = f"{SELECTION}["
    if not (nodeid.startswith(prefix) and nodeid.endswith("]")):
        return None
    method = nodeid[len(prefix) : -1]
    return method if method in methods else None


class DriftRecorder:
    """One run's drift state: its summariser and each read's final outcome.

    Attributes:
        summariser: The run's summariser, recording the reads whose line lists a field.
        outcomes: Each read's method and final outcome.
    """

    def __init__(self, methods: frozenset[str]) -> None:
        """Record the reads of ``methods``, the run's read cases."""
        self._methods = methods
        self.summariser = Summariser()
        self.outcomes: dict[str, str] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Fold a read item's phase report into its outcome; ignore any other item."""
        method = read_method(report.nodeid, self._methods)
        if method is None:
            return
        outcome = final_outcome(self.outcomes.get(method), report.outcome, report.when)
        if outcome is not None:
            self.outcomes[method] = outcome

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        """Write the closing line on its own line, then set the run's exit; on a stop too."""
        terminal = session.config.pluginmanager.get_plugin("terminalreporter")
        if terminal is not None:
            terminal.write("\n")
        live_run.emit(session.config, closing_line(self.outcomes, self.summariser.listed))
        session.exitstatus = run_exit(int(exitstatus), bool(self.outcomes))


def pytest_sessionstart(session: pytest.Session) -> None:
    """Install the drift summariser in the run's configuration and register the recorder."""
    config = session.config
    current = live_run.run_config(config)
    recorder = DriftRecorder(frozenset(case.method for case in current.registry.cases))
    config.stash[RUN_CONFIG] = dataclasses.replace(current, summariser=recorder.summariser)
    config.pluginmanager.register(recorder, RECORDER_NAME)
