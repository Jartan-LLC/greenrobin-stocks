"""The quiet-stream probe offline: a child run of ``test_quiet_stream`` on a lost session.

The child is a separate ``python -m pytest -m integration`` from the checkout root, through
``run_offline``, selecting ``test_quiet_stream`` alone, on the real stored-session login and
renewal routines. Its whole output must hold none of the scenario's planted values.
"""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from greenrobin_stocks._sessions import wire
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.live_run import STOP_RETURNCODE
from tests.integration.offline import run_offline
from tests.integration.scenarios import quiet_stream_session_lost

pytestmark = pytest.mark.unit

QUIET_STREAM = ["tests/integration/test_live.py::test_quiet_stream", "-v", "-rA", "-l"]


def test_a_session_lost_during_the_probe_stops_the_run_with_the_setup_message(tmp_path: Path):
    run = run_offline(
        scenario=quiet_stream_session_lost.__name__,
        selection=QUIET_STREAM,
        plugins=[quiet_stream_session_lost.__name__],
        tmp_path=tmp_path,
    )

    assert run.exit_code == STOP_RETURNCODE, run.output
    assert SETUP_MESSAGE in run.output
    assert "quiet stream:" not in run.output
    requests = [(method, urlsplit(url)._replace(query="").geturl()) for method, url in run.requests]
    assert requests == [
        ("GET", wire.CHECK_URL),
        ("GET", quiet_stream_session_lost.QUOTES_URL),
        ("POST", wire.TOKEN_URL),
    ]
    planted = [value for value in quiet_stream_session_lost.PLANTED if value in run.output]
    assert planted == []
