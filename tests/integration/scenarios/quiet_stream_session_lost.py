"""A session lost during the quiet-stream probe: the probe must stop the run.

The run logs in through the real live login on a stored file holding planted tokens, which
the check accepts. The probe's first opening sends the quotes read, which Robinhood refuses
with a 401, and the token endpoint then refuses the refresh, so the opening raises
``FullLoginRequiredError`` before any WebSocket is opened. Loaded with ``-p`` too, so its
``pytest_configure`` sets the run's client source after the offline plugin's.
"""

import dataclasses
from typing import Final

import pytest

from greenrobin_stocks._sessions import wire
from tests.conftest import API, HttpMock
from tests.integration.live_run import RUN_CONFIG
from tests.integration.offline import OFFLINE_HTTP, planted_record, stored_session_client

QUOTES_URL: Final = f"{API}/quotes/"

ACCESS_TOKEN: Final = "acc-Rv4Gc"  # noqa: S105 -- synthetic
REFRESH_TOKEN: Final = "ref-Ud7Lx"  # noqa: S105 -- synthetic
DEVICE_TOKEN: Final = "dev-Ob2Wm"  # noqa: S105 -- synthetic
QUOTES_BODY: Final = "body-Yk5Sn"
REFRESH_BODY: Final = "body-Jt9Pe"
PLANTED: Final = (ACCESS_TOKEN, REFRESH_TOKEN, DEVICE_TOKEN, QUOTES_BODY, REFRESH_BODY)

RECORD: Final = planted_record(ACCESS_TOKEN, REFRESH_TOKEN, DEVICE_TOKEN, issued_at=1_700_000_000.0)


def replies(http: HttpMock) -> None:
    """Accept the check, then refuse the quotes read and the refresh, with planted bodies."""
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})
    http.get(QUOTES_URL, status=401, json={"detail": QUOTES_BODY})
    http.post(wire.TOKEN_URL, status=400, json={"error": REFRESH_BODY})


def pytest_configure(config: pytest.Config) -> None:
    """Log the run in through the live login from a stored file holding the planted tokens."""
    http = config.stash[OFFLINE_HTTP]
    config.stash[RUN_CONFIG] = dataclasses.replace(
        config.stash[RUN_CONFIG], client_source=lambda: stored_session_client(http, RECORD)
    )
