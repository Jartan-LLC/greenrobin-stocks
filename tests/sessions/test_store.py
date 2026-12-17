"""The session store: the file format, the private write, and the two-lock ``locked``.

Files live in ``tmp_path``; tokens are synthetic. The routines run on both clients through
the harness, on the suite mock (they send nothing) and a fake clock, so no lock test sleeps.
The file-lock probes below lock the lock file through their own descriptor, independently
of the store.
"""

import asyncio
import contextlib
import json
import logging
import os
import stat
import sys
import threading
from collections.abc import Generator
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks._core import (
    Routine,
    blocking,
    drivers,
    make_private_dirs,
    run_async,
    run_sync,
    wait,
    write_private,
)
from greenrobin_stocks._sessions import codec, locking, store
from greenrobin_stocks._sessions.record import SessionRecord
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun, build_client, run_routine
from tests.support import posix_only

pytestmark = pytest.mark.unit

BEARER = "Bearer"
ACCESS = "synthetic-access-1"
REFRESH = "synthetic-refresh-1"
DEVICE = "synthetic-device-1"

posix_modes = posix_only("POSIX file modes")

FULL = SessionRecord(
    token_type=BEARER,
    access_token=ACCESS,
    refresh_token=REFRESH,
    device_token=DEVICE,
    issued_at=1_700_000_000.5,
    expires_in=86400,
    scope="internal",
    username="synthetic-user-1",
)
V3_FILE = {
    "token_type": "Bearer",
    "access_token": "synthetic-access-1",
    "refresh_token": "synthetic-refresh-1",
    "device_token": "synthetic-device-1",
}


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@contextlib.contextmanager
def umask(value: int) -> Generator[None, None, None]:
    previous = os.umask(value)
    try:
        yield
    finally:
        os.umask(previous)


def lock_file(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


if sys.platform == "win32":
    import msvcrt

    def probe_lock(fd: int) -> bool:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def probe_unlock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def probe_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def probe_unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def file_lock_free(path: Path) -> bool:
    """Whether a fresh descriptor can take the session file's lock now."""
    fd = os.open(lock_file(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        free = probe_lock(fd)
        if free:
            probe_unlock(fd)
        return free
    finally:
        os.close(fd)


def named_lock_held(path: Path) -> bool:
    """Whether any driver's lock registry holds the named lock of ``path``."""
    name = locking.lock_name(path)
    thread_lock = drivers._thread_locks.get(name)
    if thread_lock is not None and thread_lock.locked():
        return True
    return any(locks[name].locked() for locks in drivers._loop_locks.values() if name in locks)


# The file format


def test_a_full_record_round_trips_with_its_keys_in_order():
    data = codec.encode(FULL)

    assert list(json.loads(data.decode("utf-8"))) == [
        "token_type",
        "access_token",
        "refresh_token",
        "device_token",
        "issued_at",
        "expires_in",
        "scope",
        "username",
    ]
    assert codec.decode(data) == FULL


def test_absent_keys_are_not_written():
    record = SessionRecord(
        token_type=BEARER,
        access_token=None,
        refresh_token=REFRESH,
        device_token=None,
        issued_at=None,
        expires_in=None,
        scope=None,
        username=None,
    )

    assert json.loads(codec.encode(record)) == {
        "token_type": "Bearer",
        "refresh_token": "synthetic-refresh-1",
    }
    assert codec.decode(codec.encode(record)) == record


def test_a_four_key_file_decodes_with_unknown_age():
    assert codec.decode(json.dumps(V3_FILE).encode()) == SessionRecord(
        token_type=BEARER,
        access_token=ACCESS,
        refresh_token=REFRESH,
        device_token=DEVICE,
        issued_at=None,
        expires_in=None,
        scope=None,
        username=None,
    )


def test_unknown_keys_are_ignored_and_one_token_is_enough():
    data = json.dumps({"token_type": "Bearer", "access_token": "synthetic-access-1", "extra": 1})

    record = codec.decode(data.encode())

    assert record is not None
    assert (record.access_token, record.refresh_token) == ("synthetic-access-1", None)


def test_an_integral_issue_time_is_kept():
    record = codec.decode(json.dumps({**V3_FILE, "issued_at": 1_700_000_000}).encode())

    assert record is not None
    assert record.issued_at == 1_700_000_000


UNUSABLE: list[tuple[str, bytes]] = [
    ("not-utf-8", b"\xff\xfe{}"),
    ("not-json", b"not json"),
    ("empty", b""),
    ("array", b"[]"),
    ("string", b'"Bearer"'),
    ("null", b"null"),
    (
        "nested-deeper-than-the-decoder-goes",
        b'{"token_type": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
    ),
    *(
        (name, json.dumps(payload).encode())
        for name, payload in [
            ("no-token-type", {k: v for k, v in V3_FILE.items() if k != "token_type"}),
            ("empty-token-type", {**V3_FILE, "token_type": ""}),
            ("token-type-not-str", {**V3_FILE, "token_type": 1}),
            ("neither-token", {"token_type": "Bearer", "device_token": "synthetic-device-1"}),
            ("both-tokens-empty", {**V3_FILE, "access_token": "", "refresh_token": ""}),
            ("access-not-str", {**V3_FILE, "access_token": 7}),
            ("refresh-not-str", {**V3_FILE, "refresh_token": ["synthetic"]}),
            ("device-not-str", {**V3_FILE, "device_token": 7}),
            ("issued-at-str", {**V3_FILE, "issued_at": "1700000000"}),
            ("issued-at-bool", {**V3_FILE, "issued_at": True}),
            ("issued-at-nan", {**V3_FILE, "issued_at": float("nan")}),
            ("issued-at-infinity", {**V3_FILE, "issued_at": float("inf")}),
            ("issued-at-too-large-for-a-float", {**V3_FILE, "issued_at": 10**400}),
            ("expires-in-zero", {**V3_FILE, "expires_in": 0}),
            ("expires-in-float", {**V3_FILE, "expires_in": 86400.0}),
            ("expires-in-bool", {**V3_FILE, "expires_in": True}),
            ("expires-in-too-large-for-a-float", {**V3_FILE, "expires_in": 10**400}),
            ("scope-not-str", {**V3_FILE, "scope": 1}),
            ("username-not-str", {**V3_FILE, "username": ["synthetic-user-1"]}),
        ]
    ),
]


@pytest.mark.parametrize("data", [data for _, data in UNUSABLE], ids=[n for n, _ in UNUSABLE])
def test_an_unusable_file_decodes_to_none(data: bytes):
    assert codec.decode(data) is None


# The private write and the directory rule


def test_write_private_writes_the_bytes_and_replaces_the_file(tmp_path: Path):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(b"old")

    write_private(target, b"new")

    assert target.read_bytes() == b"new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["robinhood.session.json"]


@posix_modes
@pytest.mark.parametrize("mask", [0o022, 0o000, 0o277], ids=["022", "000", "0277"])
@pytest.mark.parametrize("before", [None, 0o644, 0o666], ids=["new", "0644", "0666"])
def test_write_private_leaves_the_file_0600(tmp_path: Path, mask: int, before: int | None):
    target = tmp_path / "robinhood.session.json"
    if before is not None:
        target.write_bytes(b"old")
        target.chmod(before)

    with umask(mask):
        write_private(target, b"new")

    assert mode(target) == 0o600
    assert target.read_bytes() == b"new"


@posix_modes
@pytest.mark.parametrize("mask", [0o022, 0o277], ids=["022", "0277"])
def test_created_directories_are_0700_and_the_existing_one_is_kept(tmp_path: Path, mask: int):
    tmp_path.chmod(0o751)
    target = tmp_path / "one" / "two" / "robinhood.session.json"

    with umask(mask):
        write_private(target, b"new")

    assert mode(tmp_path / "one") == 0o700
    assert mode(tmp_path / "one" / "two") == 0o700
    assert mode(tmp_path) == 0o751
    assert mode(target) == 0o600


@posix_modes
def test_an_existing_0755_directory_keeps_its_mode(tmp_path: Path):
    directory = tmp_path / "shared"
    directory.mkdir()
    directory.chmod(0o755)

    write_private(directory / "robinhood.session.json", b"new")

    assert mode(directory) == 0o755


def test_a_level_another_process_creates_meanwhile_counts_as_existing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    raced = tmp_path / "one"
    target = raced / "two"
    real_mkdir = Path.mkdir

    def lose_the_race(
        self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
    ) -> None:
        if self == raced:
            real_mkdir(self)  # the other process creates it between the check and the mkdir
            raise FileExistsError(self)
        real_mkdir(self, mode, parents, exist_ok)

    monkeypatch.setattr(Path, "mkdir", lose_the_race)

    make_private_dirs(target)

    assert raced.is_dir()
    assert target.is_dir()


def test_a_failed_write_leaves_no_temporary_file_and_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(b"old")

    def refuse(*_: object, **__: object) -> None:
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError, match="synthetic replace failure"):
        write_private(target, b"new")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["robinhood.session.json"]
    assert target.read_bytes() == b"old"


def test_write_private_puts_the_data_on_disk_before_the_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(b"old")
    synced: list[tuple[int, bytes]] = []
    real_fsync = os.fsync

    def recording_fsync(fd: int) -> None:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            synced.append((os.fstat(fd).st_size, target.read_bytes()))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", recording_fsync)

    write_private(target, b"new data")

    # The file synced once, holding the whole new data, while the target still held the old.
    assert synced == [(len(b"new data"), b"old")]
    assert target.read_bytes() == b"new data"


@posix_modes
def test_write_private_syncs_the_directory_after_the_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(b"old")
    synced: list[tuple[bool, bytes]] = []
    real_fsync = os.fsync

    def recording_fsync(fd: int) -> None:
        synced.append((os.path.samestat(os.fstat(fd), tmp_path.stat()), target.read_bytes()))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", recording_fsync)

    write_private(target, b"new data")

    # The file first, then its directory once the target holds the new data.
    assert synced == [(False, b"old"), (True, b"new data")]


@posix_modes
def test_a_directory_that_refuses_the_sync_still_gets_the_new_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    real_fsync = os.fsync

    def refuse_directories(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(22, "synthetic: no fsync on this directory")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", refuse_directories)

    write_private(target, b"new data")

    assert target.read_bytes() == b"new data"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["robinhood.session.json"]


# The routines, on both clients


def save_load(path: Path, record: SessionRecord) -> Routine[list[SessionRecord | None]]:
    handle = yield from locking.locked(path)
    try:
        absent = yield from store.load(handle)
        yield from store.save(handle, record)
        loaded = yield from store.load(handle)
    finally:
        handle.release()
    return [absent, loaded]


def under_lock(path: Path) -> Routine[bool]:
    handle = yield from locking.locked(path)
    try:
        return not file_lock_free(path)
    finally:
        handle.release()


def test_locked_save_load_then_release(
    logged_out_client: greenrobin_stocks.Client, harness_run: HarnessRun, tmp_path: Path
):
    path = tmp_path / "sessions" / "robinhood.session.json"

    results = run_routine(logged_out_client, save_load(path, FULL))

    assert results == [None, FULL]
    assert codec.decode(path.read_bytes()) == FULL
    assert lock_file(path).exists()
    assert not named_lock_held(path)
    assert file_lock_free(path)
    assert harness_run.clock.waits == []


def locked_save(path: Path, record: SessionRecord) -> Routine[None]:
    handle = yield from locking.locked(path)
    try:
        yield from store.save(handle, record)
    finally:
        handle.release()


def test_a_save_removes_a_temporary_file_a_killed_save_left_and_nothing_else(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path
):
    # GIVEN a file named as a save's new file, and files whose names are close to it
    path = tmp_path / "sessions" / "robinhood.session.json"
    path.parent.mkdir()
    left = path.parent / ".robinhood.session.json.3fa09c1e.tmp"
    kept = {
        ".robinhood2.session.json.3fa09c1e.tmp",  # another session_name's
        ".robinhood.session.json.3fa09c1.tmp",
        ".robinhood.session.json.3fa09c1e.bak",
        "robinhood.session.json.3fa09c1e.tmp",
        # Eight characters, but not the lower-case hex digits a save writes
        ".robinhood.session.json.backup_1.tmp",
        "notes.tmp",
    }
    for name in [left.name, *kept]:
        (path.parent / name).write_bytes(b"synthetic")

    run_routine(logged_out_client, locked_save(path, FULL))

    # THEN only the left-over new file is gone
    assert not left.exists()
    assert {p.name for p in path.parent.iterdir()} == kept | {path.name, lock_file(path).name}
    assert codec.decode(path.read_bytes()) == FULL


def test_a_save_keeps_a_temporary_file_named_in_upper_case_hex(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path
):
    # GIVEN a directory that tells letter case apart, holding a file named as a save's new file
    # but in upper-case hex digits
    path = tmp_path / "sessions" / "robinhood.session.json"
    path.parent.mkdir()
    probe = path.parent / "case-probe"
    probe.touch()
    if (path.parent / probe.name.upper()).exists():
        pytest.skip("the directory ignores letter case, so both spellings name one file")
    probe.unlink()
    kept = path.parent / ".robinhood.session.json.3FA09C1E.tmp"
    kept.write_bytes(b"synthetic")

    run_routine(logged_out_client, locked_save(path, FULL))

    # THEN the save leaves it in place
    assert {p.name for p in path.parent.iterdir()} == {kept.name, path.name, lock_file(path).name}


def test_the_new_file_a_save_writes_is_named_as_the_next_save_removes(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a save whose new file's name is recorded
    path = tmp_path / "sessions" / "robinhood.session.json"
    names: list[str] = []
    real_open = os.open

    def recording(path: str | os.PathLike[str], flags: int, mode: int = 0o777) -> int:
        fd = real_open(path, flags, mode)
        if os.fspath(path).endswith(".tmp"):
            names.append(os.fspath(path))
        return fd

    monkeypatch.setattr(os, "open", recording)
    run_routine(logged_out_client, locked_save(path, FULL))

    # WHEN a file of that name is left beside the session file, as a killed save leaves it,
    # and the session is saved again
    (left,) = (Path(name) for name in names)
    left.write_bytes(b"synthetic")
    run_routine(logged_out_client, locked_save(path, FULL))

    assert left.parent == path.parent
    assert not left.exists()


def test_the_file_lock_is_held_until_release(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"

    assert run_routine(logged_out_client, under_lock(path)) is True
    assert file_lock_free(path)


@posix_modes
def test_the_lock_file_is_0600(logged_out_client: greenrobin_stocks.Client, tmp_path: Path):
    path = tmp_path / "robinhood.session.json"

    with umask(0o277):
        run_routine(logged_out_client, under_lock(path))

    assert mode(lock_file(path)) == 0o600


@posix_modes
def test_a_lock_file_planted_as_a_symlink_is_refused_and_its_target_keeps_its_mode(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"
    target = tmp_path / "someone-elses-file"
    target.write_bytes(b"kept")
    target.chmod(0o644)
    lock_file(path).symlink_to(target)

    with pytest.raises(OSError, match="symbolic links"):
        run_routine(logged_out_client, locking.locked(path))

    assert mode(target) == 0o644
    assert target.read_bytes() == b"kept"
    assert not named_lock_held(path)


def test_an_unusable_file_logs_once_without_its_content(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    path = tmp_path / "robinhood.session.json"
    planted = "planted-Content-7"
    path.write_text(json.dumps({"token_type": "Bearer", "access_token": 7, "x": planted}))
    path.chmod(0o600)  # a loose file would also log read_private's WARNING

    def load_locked() -> Routine[SessionRecord | None]:
        handle = yield from locking.locked(path)
        try:
            return (yield from store.load(handle))
        finally:
            handle.release()

    with caplog.at_level(logging.DEBUG, logger="greenrobin_stocks"):
        assert run_routine(logged_out_client, load_locked()) is None

    [record] = caplog.records
    assert record.name == "greenrobin_stocks._sessions.store"
    assert record.levelno == logging.INFO
    assert str(path) in record.getMessage()
    assert planted not in record.getMessage()
    assert "access_token" not in record.getMessage()


class ReleasingClock(FakeClock):
    """A fake clock whose first wait releases a descriptor the test holds the lock on."""

    def __init__(self, fd: int) -> None:
        super().__init__()
        self._fd = fd

    def _advance(self, seconds: float) -> None:
        if not self.waits:
            probe_unlock(self._fd)
        super()._advance(seconds)


def test_a_held_file_lock_makes_locked_wait_then_proceed(
    logged_out_client: greenrobin_stocks.Client, harness_run: HarnessRun, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"
    fd = os.open(lock_file(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        assert probe_lock(fd)
        clock = ReleasingClock(fd)
        harness_run.client._state.set_clock(clock)

        assert run_routine(logged_out_client, under_lock(path)) is True
    finally:
        os.close(fd)

    assert clock.waits == [locking.LOCK_RETRY_SECONDS]
    assert file_lock_free(path)


def test_a_failed_acquisition_releases_the_named_lock(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "robinhood.session.json"

    def refuse(_: int) -> bool:
        raise OSError("synthetic lock failure")

    monkeypatch.setattr(locking, "_try_lock", refuse)

    with pytest.raises(OSError, match="synthetic lock failure"):
        run_routine(logged_out_client, locking.locked(path))
    assert not named_lock_held(path)
    assert file_lock_free(path)


def holding_then(path: Path, step: Routine[None]) -> Routine[None]:
    handle = yield from locking.locked(path)
    try:
        yield from step
    finally:
        handle.release()


def interrupt() -> None:
    raise KeyboardInterrupt


def test_release_runs_synchronously_when_a_sync_routine_is_closed(http: HttpMock, tmp_path: Path):
    path = tmp_path / "robinhood.session.json"
    client = build_client(greenrobin_stocks.Client, handler=http.handle, logged_in=False)

    with pytest.raises(KeyboardInterrupt):
        run_sync(client._state, holding_then(path, blocking(interrupt)))
    client.close()

    assert not named_lock_held(path)
    assert file_lock_free(path)


class StuckClock(FakeClock):
    """A fake clock whose awaitable wait never ends, and says when it has started."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting = asyncio.Event()

    async def asleep(self, seconds: float) -> None:
        self.waiting.set()
        await asyncio.Event().wait()


def test_release_runs_synchronously_when_a_cancelled_task_closes_the_routine(
    http: HttpMock, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"

    async def scenario() -> None:
        clock = StuckClock()
        client = build_client(
            greenrobin_stocks.AsyncClient, handler=http.handle, logged_in=False, clock=clock
        )
        task = asyncio.create_task(run_async(client._state, holding_then(path, wait(60))))
        await clock.waiting.wait()
        assert named_lock_held(path)
        assert not file_lock_free(path)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await client.close()

    asyncio.run(scenario())

    assert not named_lock_held(path)
    assert file_lock_free(path)


def test_an_abandoned_attempt_frees_the_file_lock_once_it_completes(
    http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "robinhood.session.json"
    started, proceed, finished = threading.Event(), threading.Event(), threading.Event()
    attempt = locking._attempt

    def blocked_attempt(lock_path: locking.LockFile, holder: locking.AttemptHolder) -> int | None:
        started.set()
        proceed.wait(10)
        try:
            return attempt(lock_path, holder)
        finally:
            finished.set()

    monkeypatch.setattr(locking, "_attempt", blocked_attempt)

    async def scenario() -> None:
        client = build_client(greenrobin_stocks.AsyncClient, handler=http.handle, logged_in=False)
        task = asyncio.create_task(run_async(client._state, locking.locked(path)))
        assert await asyncio.to_thread(started.wait, 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        proceed.set()
        assert await asyncio.to_thread(finished.wait, 10)
        await client.close()

    asyncio.run(scenario())

    assert not named_lock_held(path)
    assert file_lock_free(path)


def interrupted_offer(monkeypatch: pytest.MonkeyPatch, *, after_handing_over: bool) -> None:
    """Make the hand-over of the locked descriptor raise ``KeyboardInterrupt``.

    Before handing over, the attempt still owns the descriptor; after, the holder does.
    """
    offer = locking.AttemptHolder.offer

    def interrupt_offer(holder: locking.AttemptHolder, fd: int) -> bool:
        if after_handing_over:
            offer(holder, fd)
        raise KeyboardInterrupt

    monkeypatch.setattr(locking.AttemptHolder, "offer", interrupt_offer)


@pytest.mark.parametrize("after_handing_over", [False, True], ids=["before", "after"])
def test_an_interrupted_hand_over_frees_the_file_lock_once(
    logged_out_client: greenrobin_stocks.Client,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    after_handing_over: bool,
):
    # GIVEN a Ctrl-C landing between taking the file lock and handing its descriptor over
    path = tmp_path / "robinhood.session.json"
    interrupted_offer(monkeypatch, after_handing_over=after_handing_over)

    with pytest.raises(KeyboardInterrupt):
        run_routine(logged_out_client, locking.locked(path))

    # THEN both locks are free, the descriptor released once (a second close would raise)
    assert not named_lock_held(path)
    assert file_lock_free(path)


def test_an_interrupt_building_the_attempt_holder_leaves_both_locks_free(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Ctrl-C landing while ``locked`` builds the holder for its file-lock attempt
    path = tmp_path / "robinhood.session.json"

    def interrupted_holder(*_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(locking.AttemptHolder, "__init__", interrupted_holder)

    with pytest.raises(KeyboardInterrupt):
        run_routine(logged_out_client, locking.locked(path))

    # THEN the next lock attempt finds both locks free, so it doesn't wait
    assert not named_lock_held(path)
    assert file_lock_free(path)


def test_an_interrupt_after_the_hand_over_frees_both_locks(
    logged_out_client: greenrobin_stocks.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a Ctrl-C landing after the attempt handed its descriptor over, before ``locked``
    # holds it in the handle it returns
    path = tmp_path / "robinhood.session.json"

    def interrupted_handle(*_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(locking.HeldFile, "__init__", interrupted_handle)

    with pytest.raises(KeyboardInterrupt):
        run_routine(logged_out_client, locking.locked(path))

    # THEN the next lock attempt finds both locks free, so it doesn't wait
    assert not named_lock_held(path)
    assert file_lock_free(path)
