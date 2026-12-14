"""The live suite: read-only calls of ``Client``'s read methods on the owner's account.

It runs only by hand, never in CI. It logs in from the stored session only, calls each read
method once, and prints for each its counts and field names, or for a failure the method, the
exception type and the HTTP status. It places, changes or cancels no order, moves no money and
edits nothing on the account.

Run it from the checkout root::

    make test-integration

Run the read cases alone::

    make test-integration ARGS='tests/integration/test_live.py::test_read'

``test_refresh`` renews the stored session: the pair rotates, and the file keeps
the new pair. Run it alone::

    make test-integration ARGS='tests/integration/test_live.py::test_refresh'

``test_quiet_stream`` subscribes to quotes again and again, each time sending nothing for a
longer pause, and reports which pauses the stream lasted through. Its pauses and reads stay
within ``PROBE_BOUND_SECONDS`` (``cases/streaming.py``); ``final_gate_run_sheet.md``'s
quiet-stream section gives its lines. Run it alone, or leave it out of a run::

    make test-integration ARGS='tests/integration/test_live.py::test_quiet_stream'
    make test-integration ARGS="-k 'not test_quiet_stream'"

``test_uncovered`` names each public ``Client`` method with neither a read case nor a
never-call entry, and fails when it names one. Run it alone::

    make test-integration ARGS='tests/integration/test_live.py::test_uncovered'

When the stored session can't be renewed, the run stops before any case and says to run the
setup. Run it from the checkout root, with the suite stopped and the owner present to
approve the login in the Robinhood app::

    python -m tests.integration.setup_session
"""

import dataclasses

import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._sessions import codec
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import SessionState
from tests.integration import live_run, registry
from tests.integration.cases import streaming
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.live_run import CaseRunner, RunConfig, run_case
from tests.integration.registry import ReadCase

pytestmark = pytest.mark.integration


def test_read(case: ReadCase, case_runner: CaseRunner, pytestconfig: pytest.Config) -> None:
    """Call the case's method once and report what came back."""
    run_case(pytestconfig, case_runner, case)


def pair_rotated(before: SessionRecord, after: SessionRecord, saved: SessionRecord | None) -> bool:
    """Whether a renewal rotated the pair, and the session file holds the new one.

    Args:
        before: The client's record before the renewal.
        after: The client's record after it.
        saved: The session file's record after it, or ``None`` when there is none.

    Returns:
        True when both tokens changed and ``saved`` holds ``after``'s pair.
    """
    return (
        before.access_token != after.access_token
        and before.refresh_token != after.refresh_token
        and saved is not None
        and saved.same_pair(after)
    )


def _read_once(client: Client) -> bool:
    """Make one read; False when the session couldn't be renewed before it."""
    try:
        client.load_user_profile()
    except FullLoginRequiredError:
        return False
    return True


def test_refresh(run_client: Client, pytestconfig: pytest.Config) -> None:
    """Renew the stored session before one read, and report whether the pair rotated.

    The current record is made expired in memory only, so the pre-request check renews it
    and the renewal saves the rotated pair to the session file.
    """
    sessions = run_client._state.get(SessionState)
    current = sessions.current
    assert current is not None
    before = current.record
    expired = dataclasses.replace(before, issued_at=0.0, expires_in=0)
    run_client._state.get(SessionState).make_current(
        run_client._state, dataclasses.replace(current, record=expired)
    )
    if not _read_once(run_client):
        live_run.stop(SETUP_MESSAGE)
    renewed = sessions.current
    assert renewed is not None
    session_file = current.session_file
    saved = None if session_file is None else codec.decode(session_file.read_bytes())
    if pair_rotated(before, renewed.record, saved):
        live_run.emit(pytestconfig, "refresh: pair rotated")
        return
    live_run.emit(pytestconfig, "refresh: pair not rotated")
    pytest.fail("refresh: pair not rotated", pytrace=False)


def test_quiet_stream(run_client: Client, pytestconfig: pytest.Config) -> None:
    """Pause ever longer on new quote subscriptions; report the pauses the stream lasted.

    It only reads. A pause the stream didn't last through doesn't fail it: only an
    exception other than the stream ending or going silent does. A session that can't be
    renewed for an opening stops the run, as during any other read.
    """
    try:
        results = streaming.probe_quiet_stream(run_client)
    except FullLoginRequiredError:
        live_run.stop(SETUP_MESSAGE)
    for line in streaming.probe_lines(results):
        live_run.emit(pytestconfig, line)


def test_uncovered(run_config: RunConfig, pytestconfig: pytest.Config) -> None:
    """Name each public ``Client`` method with neither a read case nor a never-call entry.

    It takes no client, so it sends no request and logs nothing in.
    """
    names = registry.uncovered(Client, run_config.registry)
    for name in names:
        live_run.emit(pytestconfig, f"uncovered: {name}")
    if not names:
        live_run.emit(pytestconfig, "uncovered: none")
        return
    pytest.fail("uncovered", pytrace=False)
