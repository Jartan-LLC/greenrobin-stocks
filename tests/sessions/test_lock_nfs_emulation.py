"""The session file lock under process-associated locks, as NFS emulates ``flock``.

Since Linux 2.6.12 an NFS client emulates ``flock`` with ``fcntl`` byte-range locks on the whole
file (``man 2 flock``), and some systems implement ``flock`` that way locally (Python's
``fcntl.flock`` documentation). Those record locks belong to the process (``man 2 fcntl``): a
second descriptor of the same process is granted the lock its first holds, and closing any
descriptor of the file releases every lock the process holds on it. Each case stands that
emulation in with ``fcntl.lockf``, a whole-file record lock, patched in for ``fcntl.flock``.

One session file is shared by a ``Client`` taking its locks and an ``AsyncGuardedClient`` of
the same process whose guarded call renews the expired session under them: the named lock
doesn't serialise the two kinds, so only the file lock does. Another process probes the lock
through ``lockf`` too, while the ``AsyncGuardedClient``'s refresh is out, that is while it
holds the locks.
"""

import asyncio
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import cast

import httpx2
import pytest

from greenrobin_stocks._core import Routine, set_clock
from greenrobin_stocks._sessions import locking, wire
from tests.harness import FakeClock, build_client
from tests.sessions import support
from tests.sessions.cross_process import SAMPLE_ANSWER, WAIT_SECONDS, TokenEndpoint
from tests.sessions.renewal_support import AsyncHandler, async_guarded_client, bound_clients

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="fcntl record locks are POSIX"),
]

START = FakeClock().now()
LIFETIME = 3600

# Another process tries the whole-file record lock once, without waiting, and says whether it
# got it.
_PROBE = """
import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_RDWR)
try:
    fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    print("refused")
else:
    print("taken")
"""
_PROBE_SECONDS = 30
# Far longer than a release that waits for nothing takes.
_RELEASE_SECONDS = 5


@pytest.fixture(autouse=True)
def _record_locks(monkeypatch: pytest.MonkeyPatch) -> None:
    import fcntl  # noqa: PLC0415 -- POSIX only; the module is skipped on Windows

    monkeypatch.setattr(fcntl, "flock", fcntl.lockf)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    support.write_session_file(
        path := session_dir / "robinhood.session.json",
        support.saved_record(issued_at=START, expires_in=LIFETIME),
    )
    return path


def another_process_takes(session_file: Path) -> bool:
    """Whether another process can take the session file's lock now (it releases it at exit)."""
    lock_file = session_file.with_name(f"{session_file.name}.lock")
    result = subprocess.run(  # noqa: S603 -- this interpreter, isolated, on a fixed script
        [sys.executable, "-I", "-c", _PROBE, str(lock_file)],
        capture_output=True,
        text=True,
        check=True,
        timeout=_PROBE_SECONDS,
    )
    return result.stdout.strip() == "taken"


class LockWaitClock(FakeClock):
    """A fake clock that calls ``on_lock_wait`` with each file-lock wait's number, from 1."""

    def __init__(self, on_lock_wait: Callable[[int], None]) -> None:
        super().__init__()
        self._on_lock_wait = on_lock_wait

    def _advance(self, seconds: float) -> None:
        if seconds == locking.LOCK_RETRY_SECONDS:
            self._on_lock_wait(self.waits.count(locking.LOCK_RETRY_SECONDS) + 1)
        super()._advance(seconds)


def probing_refreshes(
    endpoint: TokenEndpoint, session_file: Path, seen: list[bool]
) -> AsyncHandler:
    """The endpoint's async handler, probing the lock from another process at each refresh."""

    async def handle(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and str(request.url) == wire.TOKEN_URL:
            seen.append(another_process_takes(session_file))
        return await endpoint.handle_async(request)

    return handle


def probing_under_lock(session_file: Path) -> Routine[bool]:
    handle = yield from locking.locked(session_file)
    try:
        return another_process_takes(session_file)
    finally:
        handle.release()


def renew_on_a_guarded_call(
    handler: AsyncHandler, session_dir: Path, on_lock_wait: Callable[[int], None]
) -> object:
    """Log an ``AsyncGuardedClient`` in from the file, expire it, and make its guarded call."""

    async def main() -> object:
        client = async_guarded_client(handler, session_path=session_dir)
        clock = LockWaitClock(on_lock_wait)
        set_clock(client._state, clock)
        try:
            await client.login()
            clock.sleep(LIFETIME + 1)
            return await asyncio.wait_for(client.fetch_sample(), WAIT_SECONDS)
        finally:
            await cast("httpx2.AsyncClient", client._state.http).aclose()

    return asyncio.run(main())


def test_a_second_client_of_the_process_waits_while_the_first_holds_the_file(
    session_dir: Path, session_file: Path
):
    # GIVEN a Client holding the session file's locks, and an AsyncGuardedClient of the same
    # process whose first wait for the file lock checks the lock from another process, then
    # lets the Client release it
    endpoint = TokenEndpoint()
    holder = build_client(
        bound_clients(session_path=session_dir)[0], handler=endpoint.handle, logged_in=False
    )
    held = support.run_on(holder, lambda _: locking.locked(session_file))
    seen_while_waiting: list[bool] = []
    seen_while_refreshing: list[bool] = []

    def check_then_release(wait: int) -> None:
        if wait > 1:
            pytest.fail("waited again after the other client released the lock")
        seen_while_waiting.append(another_process_takes(session_file))
        held.release()

    # WHEN the AsyncGuardedClient's guarded call renews the expired session
    try:
        result = renew_on_a_guarded_call(
            probing_refreshes(endpoint, session_file, seen_while_refreshing),
            session_dir,
            check_then_release,
        )
    finally:
        held.release()
        cast("httpx2.Client", holder._state.http).close()

    # THEN it waited once for the Client's turn to end, its tries left the Client's lock in
    # place, it renewed holding the lock against other processes, and released it
    assert seen_while_waiting == [False]
    assert seen_while_refreshing == [False]
    assert result == SAMPLE_ANSWER
    assert endpoint.counts().refreshes == 1
    assert another_process_takes(session_file)


def test_a_turn_ending_leaves_the_lock_free_for_the_next_client_of_the_process(
    session_dir: Path, session_file: Path
):
    # GIVEN a Client that took the session file's locks, held them against other processes,
    # and released them
    endpoint = TokenEndpoint()
    first = build_client(
        bound_clients(session_path=session_dir)[0], handler=endpoint.handle, logged_in=False
    )
    try:
        assert support.run_on(first, lambda _: probing_under_lock(session_file)) is False
    finally:
        cast("httpx2.Client", first._state.http).close()
    seen_while_refreshing: list[bool] = []

    def no_lock_wait(_: int) -> None:
        pytest.fail("waited for a lock no one holds")

    # WHEN an AsyncGuardedClient of the same process renews the expired session next
    result = renew_on_a_guarded_call(
        probing_refreshes(endpoint, session_file, seen_while_refreshing),
        session_dir,
        no_lock_wait,
    )

    # THEN it took the locks without waiting, held them against other processes, and
    # released them
    assert seen_while_refreshing == [False]
    assert result == SAMPLE_ANSWER
    assert another_process_takes(session_file)


def test_a_slow_open_of_one_lock_file_holds_up_no_other_files_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client holding one session file's locks, and another Client whose attempt at a
    # second session file's lock hangs in the lock file's open, as on a hung NFS mount
    slow_file, held_file = tmp_path / "slow.session.json", tmp_path / "held.session.json"
    slow_lock_file = slow_file.with_name(f"{slow_file.name}.lock")
    endpoint = TokenEndpoint()
    holder, waiter = (
        build_client(
            bound_clients(session_path=tmp_path)[0], handler=endpoint.handle, logged_in=False
        )
        for _ in range(2)
    )
    held = support.run_on(holder, lambda _: locking.locked(held_file))
    opening, open_may_end = threading.Event(), threading.Event()
    real_open = os.open

    def slow_open(path: Path, flags: int, mode: int = 0o777) -> int:
        if path == slow_lock_file:
            opening.set()
            open_may_end.wait(_PROBE_SECONDS)
        return real_open(path, flags, mode)

    monkeypatch.setattr(os, "open", slow_open)
    taken: list[locking.HeldFile] = []
    slow = threading.Thread(
        target=lambda: taken.append(support.run_on(waiter, lambda _: locking.locked(slow_file)))
    )
    slow.start()
    releasing = threading.Thread(target=held.release)
    try:
        assert opening.wait(_PROBE_SECONDS)

        # WHEN the first Client releases its file while that open hangs
        releasing.start()
        releasing.join(_RELEASE_SECONDS)

        # THEN the release ends without waiting for the other file's open
        assert not releasing.is_alive()
    finally:
        open_may_end.set()
        slow.join(_PROBE_SECONDS)
        if releasing.ident is not None:
            releasing.join(_PROBE_SECONDS)
        held.release()
        for handle in taken:
            handle.release()
        for client in (holder, waiter):
            cast("httpx2.Client", client._state.http).close()
    assert another_process_takes(held_file)
