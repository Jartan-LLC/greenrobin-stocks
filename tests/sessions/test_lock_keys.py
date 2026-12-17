"""The session file's lock bookkeeping keys the file's resolved directory.

Two clients of one process may name one session file through different paths: here through
``real/`` and a symlink ``alias/`` to it. While one holds the file's locks, the other must not
open a second descriptor of the lock file: where the platform's lock belongs to the process
(``test_lock_nfs_emulation.py``), that descriptor would be granted the held lock, and closing it
would release the first's. A spy on ``os.open`` records every open of a lock file, and whether
the first client had released its locks when it came. The path a client opens, holds and names
in an error stays the one it was given.
"""

import asyncio
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks._core import drivers, run_async, run_sync
from greenrobin_stocks._sessions import locking
from tests.conftest import HttpMock
from tests.harness import FakeClock, build_client
from tests.support import posix_only

pytestmark = pytest.mark.unit

NAME = "robinhood.session.json"
LOCK_NAME = f"{NAME}.lock"
# Far longer than a lock attempt that waits for nothing takes.
WAIT_SECONDS = 10


@pytest.fixture
def real(tmp_path: Path) -> Path:
    real = tmp_path / "real"
    real.mkdir()
    return real


@pytest.fixture
def alias(tmp_path: Path, real: Path) -> Path:
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError as exc:  # Windows without the symlink privilege
        pytest.skip(f"symlinks can't be made here: {exc}")
    return alias


class OpenSpy:
    """Records each open of a lock file, and whether the first client had released by then."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.released = False
        self.opens: list[tuple[Path, bool]] = []
        # Set once the second client opens a lock file or starts waiting for a lock.
        self.reached = threading.Event()
        real_open = os.open

        def spy(path: Path, flags: int, mode: int = 0o777) -> int:
            if Path(path).name == LOCK_NAME:
                self.opens.append((Path(path), self.released))
                self.reached.set()
            return real_open(path, flags, mode)

        monkeypatch.setattr(locking.os, "open", spy)

    def release(self, held: locking.HeldFile) -> None:
        self.released = True
        held.release()


class WaitClock(FakeClock):
    """A fake clock that calls ``on_wait`` at the first file-lock wait, and only then."""

    def __init__(self, on_wait: Callable[[], None]) -> None:
        super().__init__()
        self._on_wait = on_wait

    def _advance(self, seconds: float) -> None:
        if seconds == locking.LOCK_RETRY_SECONDS and not self.waits:
            self._on_wait()
        super()._advance(seconds)


class SignallingLock:
    """A named thread lock that calls ``on_wait`` when an acquire finds it held, then waits."""

    def __init__(self, held: threading.Lock, on_wait: Callable[[], None]) -> None:
        self._lock = held
        self._on_wait = on_wait

    def acquire(self) -> bool:
        if self._lock.acquire(blocking=False):
            return True
        self._on_wait()
        return self._lock.acquire()

    def release(self) -> None:
        self._lock.release()

    def locked(self) -> bool:
        return self._lock.locked()


def sync_client(http: HttpMock, clock: FakeClock | None = None) -> greenrobin_stocks.Client:
    return build_client(greenrobin_stocks.Client, handler=http.handle, logged_in=False, clock=clock)


def close(client: greenrobin_stocks.Client) -> None:
    cast("httpx2.Client", client._state.http).close()


def test_a_second_client_naming_the_file_through_a_symlinked_directory_waits_unopened(
    http: HttpMock, real: Path, alias: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client holding the locks of real/<file>, and a second Client about to take them
    # through alias/<file>, which says when it starts waiting for the named or the file lock
    first = sync_client(http)
    held = run_sync(first._state, locking.locked(real / NAME))
    spy = OpenSpy(monkeypatch)
    second = sync_client(http, WaitClock(spy.reached.set))
    named_waits: list[str] = []
    thread_lock = drivers._thread_lock

    def on_named_wait(name: str) -> Callable[[], None]:
        def waiting() -> None:
            named_waits.append(name)
            spy.reached.set()

        return waiting

    def signalling(name: str) -> threading.Lock:
        return cast("threading.Lock", SignallingLock(thread_lock(name), on_named_wait(name)))

    monkeypatch.setattr(drivers, "_thread_lock", signalling)
    taken: list[locking.HeldFile] = []
    waiter = threading.Thread(
        target=lambda: taken.append(run_sync(second._state, locking.locked(alias / NAME)))
    )

    # WHEN the second Client tries, until it waits or opens the lock file, and the first then
    # releases
    waiter.start()
    try:
        assert spy.reached.wait(WAIT_SECONDS)
        spy.release(held)
        waiter.join(WAIT_SECONDS)
    finally:
        spy.release(held)
        waiter.join(WAIT_SECONDS)
        for handle in taken:
            handle.release()
        close(first)
        close(second)

    # THEN it waited for the first's named lock, which both names share, and opened the lock
    # file once, after the release, through the path it was given
    [handle] = taken
    assert named_waits == [locking.lock_name(real.resolve() / NAME)]
    assert spy.opens == [(alias / LOCK_NAME, True)]
    assert handle.path == alias / NAME


def test_an_async_client_naming_the_file_through_a_symlinked_directory_waits_unopened(
    http: HttpMock, real: Path, alias: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Client holding the locks of real/<file>, and an AsyncClient of the process whose
    # first wait for the file lock lets the Client release them
    first = sync_client(http)
    held = run_sync(first._state, locking.locked(real / NAME))
    spy = OpenSpy(monkeypatch)
    clock = WaitClock(lambda: spy.release(held))
    second = build_client(
        greenrobin_stocks.AsyncClient, handler=http.handle, logged_in=False, clock=clock
    )

    async def take() -> locking.HeldFile:
        try:
            return await run_async(second._state, locking.locked(alias / NAME))
        finally:
            await second.close()

    # WHEN the AsyncClient takes the locks through alias/<file>
    try:
        handle = asyncio.run(take())
    finally:
        spy.release(held)
        close(first)
    handle.release()

    # THEN it waited once without opening the lock file, then opened it through its own path
    assert clock.waits == [locking.LOCK_RETRY_SECONDS]
    assert spy.opens == [(alias / LOCK_NAME, True)]
    assert handle.path == alias / NAME


@posix_only("O_NOFOLLOW is POSIX")
def test_a_lock_file_planted_as_a_symlink_fails_the_open_naming_the_given_path(
    http: HttpMock, real: Path, alias: Path
):
    # GIVEN a lock file planted as a symlink in the real directory
    target = real / "someone-elses-file"
    target.write_bytes(b"kept")
    (real / LOCK_NAME).symlink_to(target)
    client = sync_client(http)

    # WHEN a client takes the file's locks through the aliased directory
    try:
        with pytest.raises(OSError, match="symbolic links") as raised:
            run_sync(client._state, locking.locked(alias / NAME))
    finally:
        close(client)

    # THEN the open fails, naming the lock file as the client named it, and the target is kept
    assert raised.value.filename == str(alias / LOCK_NAME)
    assert target.read_bytes() == b"kept"
