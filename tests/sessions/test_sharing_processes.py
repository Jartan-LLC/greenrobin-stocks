"""One rotation however a session file is shared by real processes (ST-003, SC-4).

Children are started with the ``spawn`` start method, the one Python supports alike on Linux,
macOS and Windows (NFR-005-1), and run ``cross_process.run_sharer``, a target in an importable
module. One ``TokenEndpoint`` lives in a manager process the test starts; each child's client
forwards every request to it, so it is the only transport any child has. Children use real
clocks, because their file-lock waits go through the client's clock. They inherit the
test's ``HOME`` and ``USERPROFILE``, and the session file is under ``tmp_path``. Barriers,
joins and the endpoint's hold are bounded, so a deadlock fails the case instead of hanging.

``make test`` runs these cases; CAP-015's macOS and Windows legs run them too.
"""

import multiprocessing
import time
from collections.abc import Callable, Iterator
from multiprocessing.context import SpawnProcess
from pathlib import Path
from typing import Protocol, cast

import httpx2
import pytest

from greenrobin_stocks._core import SystemClock, set_clock
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.state import SessionRecord
from tests.harness import build_client
from tests.sessions import support
from tests.sessions.cross_process import (
    INITIAL_PAIR,
    ROTATIONS,
    WAIT_SECONDS,
    EndpointManager,
    EndpointProxy,
    Mode,
    SharerResult,
    bearer,
    forwarding_handler,
    locked_load,
    remote_endpoint,
    rotated_pair,
    run_sharer,
)
from tests.sessions.renewal_support import bound_clients
from tests.sessions.support import PLANTED_DEVICE_TOKEN

pytestmark = pytest.mark.unit

PROCESSES = 3
# The pause between two of the parent's loads, so the children get the file's lock too.
LOAD_PAUSE_SECONDS = 0.01
NEW = bearer(rotated_pair(1)[0])


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def manager() -> Iterator[EndpointManager]:
    with EndpointManager(ctx=multiprocessing.get_context("spawn")) as started:
        yield started


class RunSharers(Protocol):
    """Run ``PROCESSES`` spawned sharers on the shared file in ``mode``; every one's result.

    ``prepare`` runs between the children's two barrier waits, once each is ready;
    ``while_running`` runs again and again while any child is still running.
    """

    def __call__(
        self,
        endpoint: EndpointProxy,
        mode: Mode,
        *,
        prepare: Callable[[], None] = ...,
        while_running: Callable[[], None] | None = ...,
    ) -> list[SharerResult]: ...


@pytest.fixture
def run_sharers(manager: EndpointManager, session_dir: Path) -> RunSharers:
    def run(
        endpoint: EndpointProxy,
        mode: Mode,
        *,
        prepare: Callable[[], None] = lambda: None,
        while_running: Callable[[], None] | None = None,
    ) -> list[SharerResult]:
        context = multiprocessing.get_context("spawn")
        barrier = manager.Barrier(PROCESSES + 1)
        results = manager.list()
        children = [
            context.Process(target=run_sharer, args=(endpoint, session_dir, barrier, results, mode))
            for _ in range(PROCESSES)
        ]
        try:
            for child in children:
                child.start()
            barrier.wait(WAIT_SECONDS)
            prepare()
            barrier.wait(WAIT_SECONDS)
            deadline = time.monotonic() + WAIT_SECONDS
            while while_running is not None and any(child.is_alive() for child in children):
                assert time.monotonic() < deadline, "a sharer process deadlocked"
                while_running()
            for child in children:
                child.join(WAIT_SECONDS)
            assert not any(child.is_alive() for child in children), "a sharer process deadlocked"
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join()
        # AC-003-1b: started the portable way, and each exited normally.
        assert all(isinstance(child, SpawnProcess) for child in children)
        assert [child.exitcode for child in children] == [0] * PROCESSES
        return cast("list[SharerResult]", list(results))

    return run


def write_session(session_file: Path, *, expires_in: int | None = None) -> None:
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=None if expires_in is None else 0.0, expires_in=expires_in),
    )


def stored(session_file: Path) -> SessionRecord | None:
    return store.decode(session_file.read_bytes())


# AC-003-1, 1b: three processes, old token answered 401, one rotation


def test_spawned_processes_answered_401_rotate_the_shared_session_once(
    manager: EndpointManager, run_sharers: RunSharers, session_file: Path
) -> None:
    # GIVEN three processes logged in from one file, then the old token answered 401, the
    # refresh held until all three were
    endpoint = remote_endpoint(manager, hold_for=PROCESSES)
    write_session(session_file)

    # WHEN every process makes a guarded call at about the same time
    results = run_sharers(endpoint, "call", prepare=endpoint.expire)

    # THEN one refresh, every call returned, every process ends on the new token, the file
    # holds the new pair, and nothing but the endpoint's three requests was sent
    counts = endpoint.counts()
    assert results == [SharerResult(NEW, "ok", "stored_session")] * PROCESSES
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused, counts.logins) == (1, 0, 0)
    assert counts.unexpected == ()
    record = stored(session_file)
    assert record is not None
    assert (record.access_token, record.refresh_token) == rotated_pair(1)


# AC-003-5c, processes: concurrent login() on one refused stored session


def test_spawned_processes_logging_in_on_a_refused_stored_session_rotate_once(
    manager: EndpointManager, run_sharers: RunSharers, session_file: Path
) -> None:
    # GIVEN a stored session whose check is refused 401, each check answered only once
    # every process's check has arrived, so all loaded the old pair before any 401
    endpoint = remote_endpoint(manager, expired=True)
    endpoint.hold_checks(PROCESSES)
    write_session(session_file)

    # WHEN every process calls login() at about the same time
    results = run_sharers(endpoint, "login")

    # THEN every check was refused, yet one refresh, no login, verification or approval
    # request (a prompt would fail the child's login), and every client logged in from the
    # stored session with the new pair: each went from its refused check to the renewal
    counts = endpoint.counts()
    assert results == [SharerResult(NEW, "ok", "stored_session")] * PROCESSES
    assert not counts.hold_timed_out
    assert counts.checks_refused == PROCESSES
    assert (counts.refreshes, counts.refused, counts.logins) == (1, 0, 0)
    assert counts.unexpected == ()


# AC-003-6, processes: loads in the parent see a whole session while children rotate


def test_loads_see_a_whole_session_while_processes_rotate_it(
    manager: EndpointManager, run_sharers: RunSharers, session_dir: Path, session_file: Path
) -> None:
    # GIVEN three processes whose every call renews (the stored lifetime and every
    # answer's are within the margin), and a reader in the parent
    endpoint = remote_endpoint(manager, answer_expires_in=1)
    write_session(session_file, expires_in=1)
    reader = build_client(
        bound_clients(session_path=session_dir)[0],
        handler=forwarding_handler(endpoint),
        logged_in=False,
    )
    set_clock(reader._state, SystemClock())
    loads: list[SessionRecord | None] = []

    def load() -> None:
        loads.append(support.run_on(reader, lambda _: locked_load(session_file)))
        time.sleep(LOAD_PAUSE_SECONDS)

    # WHEN the children renew and save while the parent loads the file in a loop
    try:
        results = run_sharers(endpoint, "rotate", while_running=load)
    finally:
        cast("httpx2.Client", reader._state.http).close()

    # THEN every call returned, and each load held one whole pair the endpoint issued
    counts = endpoint.counts()
    assert [result.outcome for result in results] == ["ok"] * PROCESSES
    assert counts.refreshes >= 2
    assert counts.refused == 0
    assert counts.refreshes <= PROCESSES * ROTATIONS
    assert loads
    issued = set(counts.issued)
    assert INITIAL_PAIR in issued
    for loaded in loads:
        assert loaded is not None
        assert (loaded.access_token, loaded.refresh_token) in issued
        assert loaded.device_token == PLANTED_DEVICE_TOKEN
