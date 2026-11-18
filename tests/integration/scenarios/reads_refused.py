"""Every read case of ``reads_success``, with every request refused: 400 and a planted body.

The registry, the recording client, its hooks and the planted values are ``reads_success``'s;
only the answer differs. Loaded with ``-p`` too, so its hooks run in the child.
"""

from typing import Final

import httpx2
import pytest

from tests.integration.scenarios import reads_success

PLANTED: Final = reads_success.PLANTED
REGISTRY: Final = reads_success.REGISTRY
replies = reads_success.replies
pytest_runtest_call = reads_success.pytest_runtest_call
pytest_unconfigure = reads_success.pytest_unconfigure


def refused(_request: httpx2.Request) -> httpx2.Response:
    """Refuse the request with a 400 whose body holds planted values."""
    body = {"detail": reads_success.PLANTED_BODY, "results": [reads_success.ITEM]}
    return httpx2.Response(400, json=body)


def pytest_configure(config: pytest.Config) -> None:
    """Refuse every request, after the offline plugin's configuration."""
    reads_success.configure_run(config, refused)
