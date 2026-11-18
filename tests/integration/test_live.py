"""The live suite: read-only calls of ``Client``'s read methods on the operator's account.

The operator runs it by hand at gates, never CI and never an agent. It logs in from the
stored session only, calls each read method once, and prints for each its counts and field
names, or for a failure the method, the exception type and the HTTP status. It places,
changes or cancels no order, moves no money and edits nothing on the account.

Run it from the checkout root::

    make test-integration

Run the read cases alone::

    make test-integration ARGS='tests/integration/test_live.py::test_read'

When the stored session can't be renewed, the run stops before any case and says to run the
setup. Run it from the checkout root, with the suite stopped and the owner present to
approve the login in the Robinhood app::

    python -m tests.integration.setup_session
"""

import pytest

from tests.integration.live_run import CaseRunner, run_case
from tests.integration.registry import ReadCase

pytestmark = pytest.mark.integration


def test_read(case: ReadCase, case_runner: CaseRunner, pytestconfig: pytest.Config) -> None:
    """Call the case's method once and report what came back."""
    run_case(pytestconfig, case_runner, case)
