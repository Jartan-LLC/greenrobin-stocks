"""Three probe methods on ``Client``: one never-call entry, one read case, one on neither.

Loaded with ``-p``, its ``pytest_configure`` sets the probes on ``Client`` in the child
process only, and replaces ``tests.integration.registry.uncovered`` by a wrapper that calls
the real function and keeps only the probe names. The check then reports this scenario's
probes alone, never ``Client``'s own methods, which its registry doesn't declare.
"""

from collections.abc import Sequence
from typing import Final

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.integration import registry
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase, Registry

PROBE_PREFIX: Final = "get_planted_probe_"
NEVER_CALL_PROBE: Final = "get_planted_probe_a"
CASE_PROBE: Final = "get_planted_probe_b"
UNCOVERED_PROBE: Final = "get_planted_probe_c"
PLANTED: Final[tuple[str, ...]] = ()

_real_uncovered: Final = registry.uncovered
_PATCHES: Final = pytest.StashKey[pytest.MonkeyPatch]()


def _probe(_self: Client) -> None:
    """A probe method; nothing calls it."""


def _no_value(_context: CaseContext) -> None:
    return None


REGISTRY: Final = Registry(
    (ReadCase(CASE_PROBE, _no_value),), (NeverCall(NEVER_CALL_PROBE, Kind.SESSION),)
)


def probes_only(client_cls: type[object], run_registry: Registry) -> list[str]:
    """The real ``uncovered``, keeping only the probe names."""
    return [n for n in _real_uncovered(client_cls, run_registry) if n.startswith(PROBE_PREFIX)]


def install_probes(config: pytest.Config, methods: Sequence[str]) -> None:
    """Set ``methods`` on ``Client`` and the probe-only ``uncovered``, until unconfigure."""
    patches = pytest.MonkeyPatch()
    config.stash[_PATCHES] = patches
    for method in methods:
        patches.setattr(Client, method, _probe, raising=False)
    patches.setattr(registry, "uncovered", probes_only)


def replies(http: HttpMock) -> None:
    """Register nothing: the check sends no request."""


def pytest_configure(config: pytest.Config) -> None:
    """Set all three probes on ``Client``."""
    install_probes(config, (NEVER_CALL_PROBE, CASE_PROBE, UNCOVERED_PROBE))


def pytest_unconfigure(config: pytest.Config) -> None:
    """Remove the probes and restore ``uncovered``."""
    patches = config.stash.get(_PATCHES, None)
    if patches is not None:
        patches.undo()
