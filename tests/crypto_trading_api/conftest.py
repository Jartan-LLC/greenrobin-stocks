"""The slot's clients keep their files under the test's temporary directory.

``harness_clients`` builds the harness's clients with ``session_path`` set to a directory
under ``tmp_path``, so every key file a case saves by default lands there. A case that
needs the default place, or another session name, parametrizes ``harness_clients``
itself.
"""

from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.crypto_trading_api.support import clients_in


@pytest.fixture
def key_dir(tmp_path: Path) -> Path:
    """The session directory of the harness's clients, not yet created."""
    return tmp_path / "tokens"


@pytest.fixture
def harness_clients(key_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    """The client pair, each with its session directory at ``key_dir``."""
    return clients_in(session_path=str(key_dir))
