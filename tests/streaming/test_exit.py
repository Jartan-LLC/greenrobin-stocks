"""A process that closes its ``Client`` while a stream is open exits, within a bound.

Each case runs a child process with the test's interpreter: it opens a stream on a ``Client``
against a loopback server (``loopback.SCRIPT_HEAD``), closes the client, and ends. httpx2
reads a sync WebSocket on a thread the interpreter waits for at exit, so a stream the client's
close leaves open hangs the child; the bound, half the stream's keepalive interval, makes a
hang fail rather than end late, when the keepalive send would end the read.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from greenrobin_stocks._streaming import protocol
from tests.streaming.loopback import SCRIPT_HEAD

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
BOUND = protocol.KEEPALIVE_EVERY / 2

OPEN = "quotes = client.stream_quotes(('AAPL', 'MSFT'))\n"

NEVER_CLOSED = OPEN + "client.close()\nprint('closed')\n"

CLOSED_AFTER = OPEN + "client.close()\nquotes.close()\nprint('closed')\n"

BLOCKED_READ = (
    OPEN
    + """
from greenrobin_stocks._core import SyncConnection
result = []
reader = threading.Thread(target=lambda: result.append(next(quotes, 'end')))
reader.start()
loopback.until(lambda: loopback.waiting_in(reader, SyncConnection.receive))
client.close()
reader.join()
print(result[0])
"""
)

UPGRADE_IN_FLIGHT = """
server.answer_upgrades.clear()
state = client._state
closing = threading.Event()
wait_no_upgrades = state.wait_no_upgrades
def waiting():
    closing.set()
    wait_no_upgrades()
state.wait_no_upgrades = waiting
raised = []
def open_stream():
    try:
        client.stream_quotes(('AAPL', 'MSFT'))
    except Exception as exc:
        raised.append(type(exc).__name__)
opener = threading.Thread(target=open_stream)
opener.start()
assert server.upgrade_seen.wait(loopback.LIMIT)
def answer():
    assert closing.wait(loopback.LIMIT)
    server.answer_upgrades.set()
threading.Thread(target=answer, daemon=True).start()
client.close()
opener.join()
print(raised[0])
"""


@pytest.mark.parametrize(
    ("case", "printed"),
    [
        pytest.param(NEVER_CLOSED, "closed", id="stream never closed"),
        pytest.param(CLOSED_AFTER, "closed", id="stream closed after the client"),
        pytest.param(BLOCKED_READ, "end", id="read blocked on another thread"),
        pytest.param(UPGRADE_IN_FLIGHT, "ConnectionFailedError", id="upgrade in flight"),
    ],
)
def test_a_process_that_closes_its_client_with_a_stream_open_exits(case: str, printed: str):
    done = subprocess.run(  # noqa: S603 -- the test's own interpreter and script
        [sys.executable, "-c", SCRIPT_HEAD + case],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=BOUND,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == [printed]
