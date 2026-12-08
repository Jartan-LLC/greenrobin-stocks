"""As ``uncovered_probe``, but only the probe on the never-call list and the one with a case.

Every probe method on ``Client`` is covered, so the check must name none.
"""

from typing import Final

import pytest

from tests.integration.scenarios.uncovered_probe import (
    CASE_PROBE,
    NEVER_CALL_PROBE,
    install_probes,
)
from tests.integration.scenarios.uncovered_probe import (
    REGISTRY as REGISTRY,  # noqa: PLC0414 -- the scenario's registry, re-exported
)
from tests.integration.scenarios.uncovered_probe import (
    pytest_unconfigure as pytest_unconfigure,  # noqa: PLC0414 -- the plugin's hook, re-exported
)
from tests.integration.scenarios.uncovered_probe import (
    replies as replies,  # noqa: PLC0414 -- the scenario's replies, re-exported
)

PLANTED: Final[tuple[str, ...]] = ()


def pytest_configure(config: pytest.Config) -> None:
    """Set only the covered probes on ``Client``."""
    install_probes(config, (NEVER_CALL_PROBE, CASE_PROBE))
