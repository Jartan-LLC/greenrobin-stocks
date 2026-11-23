"""The session store, the only code that touches the session file and its lock file.

It also makes their directories.

``write_private`` and ``make_private_dirs`` are plain blocking functions; ``locked``,
``load`` and ``save`` are routines that do their file work through the blocking effect. The
caller holds ``locked`` around every ``load`` and ``save``, and releases it in ``finally``.

``locked`` takes two locks, in one order: the named lock, which serialises the clients of one
kind in this process, then the file lock on ``<session file>.lock``, which serialises
processes and a ``Client`` beside an ``AsyncClient``. Its handle releases both synchronously,
because a routine closed on cancellation runs its ``finally`` where it can't yield an effect.
"""

import contextlib
import functools
import json
import logging
import math
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Final

from greenrobin_stocks._core import LockHandle, Routine, blocking, lock, wait
from greenrobin_stocks._sessions.state import SessionRecord, lifetime, text

if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        # The lock is on one byte; Windows' lock is mandatory for its bytes, and the lock
        # file holds none the store reads.
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True

    def _unlock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    # Windows has no O_NOFOLLOW, and its file modes don't apply.
    _LOCK_FILE_FLAGS: Final = os.O_RDWR | os.O_CREAT

    def _make_private(fd: int, path: Path) -> None:  # noqa: ARG001 -- the POSIX twin's signature
        path.chmod(_PRIVATE_FILE)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)

    # A lock file planted as a symlink, in a shared directory, fails the open instead of having
    # its target set to 0600; the mode is then set on the descriptor, not by path.
    _LOCK_FILE_FLAGS: Final = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW

    def _make_private(fd: int, path: Path) -> None:  # noqa: ARG001 -- the Windows twin's signature
        os.fchmod(fd, _PRIVATE_FILE)


_logger = logging.getLogger(__name__)

# The wait between two tries at a file lock another process or client holds, in seconds.
LOCK_RETRY_SECONDS: Final = 0.1

_PRIVATE_FILE: Final = 0o600
_PRIVATE_DIRECTORY: Final = 0o700
_STR_KEYS: Final = ("access_token", "refresh_token", "device_token", "scope", "username")


def encode(record: SessionRecord) -> bytes:
    """Return the session file's content for ``record``: a JSON object of its present keys.

    Args:
        record: The session to store.

    Returns:
        The UTF-8 JSON bytes, keys in the record's order.
    """
    values = {
        "token_type": record.token_type,
        "access_token": record.access_token,
        "refresh_token": record.refresh_token,
        "device_token": record.device_token,
        "issued_at": record.issued_at,
        "expires_in": record.expires_in,
        "scope": record.scope,
        "username": record.username,
    }
    return json.dumps({key: value for key, value in values.items() if value is not None}).encode()


def decode(data: bytes) -> SessionRecord | None:
    """Read a session file's content, or ``None`` when it can't be used as a session.

    A usable file is a UTF-8 JSON object with a non-empty ``token_type`` and at least one of
    ``access_token`` and ``refresh_token``; every other key it holds has the type it should,
    ``issued_at`` is a number and ``expires_in`` an ``int`` of at least 1, and each converts
    to a finite float. A key that is null, or an empty string, is absent. Unknown keys are
    ignored.

    Args:
        data: The file's bytes.

    Returns:
        The record, or ``None`` for an unusable file.
    """
    try:
        payload: object = json.loads(data.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError and JSONDecodeError both are
        return None
    if not isinstance(payload, dict):
        return None
    found = {key: value for key, value in payload.items() if value not in (None, "")}  # pyright: ignore[reportUnknownVariableType] -- JSON values
    return _record(found)  # pyright: ignore[reportUnknownArgumentType] -- every value is checked there


def _record(found: dict[str, object]) -> SessionRecord | None:
    token_type = found.get("token_type")
    strings = {key: found.get(key) for key in _STR_KEYS}
    issued_at = found.get("issued_at")
    expires_in = found.get("expires_in")
    if not isinstance(token_type, str) or not all(
        value is None or isinstance(value, str) for value in strings.values()
    ):
        return None
    if strings["access_token"] is None and strings["refresh_token"] is None:
        return None
    if issued_at is not None and (
        isinstance(issued_at, bool)
        or not isinstance(issued_at, int | float)
        or not _finite(issued_at)
    ):
        return None
    seconds = lifetime(expires_in)
    if expires_in is not None and seconds is None:
        return None
    return SessionRecord(
        token_type=token_type,
        access_token=text(strings["access_token"]),
        refresh_token=text(strings["refresh_token"]),
        device_token=text(strings["device_token"]),
        issued_at=issued_at,
        expires_in=seconds,
        scope=text(strings["scope"]),
        username=text(strings["username"]),
    )


def _finite(number: float) -> bool:
    # JSON's NaN and Infinity, which no clock check would ever find due, and an integer too
    # large for a float, which makes the clock check raise.
    try:
        return math.isfinite(number)
    except OverflowError:
        return False


def make_private_dirs(directory: Path) -> None:
    """Create ``directory`` and its missing parents, each ``0700``; leave existing ones as they are.

    Each missing level is made alone and then set to ``0700`` explicitly, because a umask can
    strip bits from the mode ``mkdir`` is given. A level another process creates meanwhile
    counts as existing.

    Args:
        directory: The directory that must exist.
    """
    missing: list[Path] = []
    level = directory
    while not level.exists() and level.parent != level:
        missing.append(level)
        level = level.parent
    for level in reversed(missing):
        try:
            level.mkdir(mode=_PRIVATE_DIRECTORY)
        except FileExistsError:
            continue
        level.chmod(_PRIVATE_DIRECTORY)


def write_private(path: Path, data: bytes) -> None:
    """Replace the file at ``path`` whole with ``data``, leaving it ``0600``.

    The directory rule of ``make_private_dirs`` applies to ``path``'s directory first. The
    data goes to a new file in that directory, created exclusively and set to ``0600``, and
    reaches the disk before the new file replaces ``path``. A reader, or the file after a
    crash, holds the old content or the new, never part of it, and the new file's mode,
    whatever the old one's was. On any failure the new file is removed. Except on Windows,
    the directory is then synced too, so the replace itself survives a power loss; a
    directory that can't be opened or synced leaves the new file in place, unsynced.

    Args:
        path: The file to write.
        data: Its whole new content.
    """
    make_private_dirs(path.parent)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as file:
            # ``mkstemp``'s 0600 goes through the umask, which can strip the owner's bits.
            temporary.chmod(_PRIVATE_FILE)
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    if sys.platform != "win32":
        # Without it a power loss can bring back the old file, whose refresh token a refresh
        # has rotated: a full login. Some file systems refuse a directory's fsync, and the new
        # file is in place by then, so a refusal isn't a failed write.
        with contextlib.suppress(OSError):
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)


def lock_name(session_file: Path) -> str:
    """Return the named lock's name for ``session_file``, one per file in the process.

    Args:
        session_file: The session file's absolute path.

    Returns:
        The lock name.
    """
    return f"greenrobin_stocks._sessions:{session_file}"


class AttemptHolder:
    """Where a file-lock attempt leaves the descriptor it locked, for the routine to take.

    An ``AsyncClient`` task cancelled while an attempt runs on a worker thread never receives
    the attempt's result. The routine then abandons the holder, and the attempt, finding it
    abandoned, unlocks and closes its own descriptor; a descriptor already left here is
    released by the abandoning routine. Without this, one cancellation would keep the file
    locked for every sharer until the process exits.
    """

    def __init__(self) -> None:
        """Start empty and not abandoned."""
        self._guard = threading.Lock()
        self._fd: int | None = None
        self._abandoned = False

    def offer(self, fd: int) -> bool:
        """Leave the locked ``fd`` for the routine; False when it has abandoned the attempt."""
        with self._guard:
            if self._abandoned:
                return False
            # One assignment hands the descriptor over, so a Ctrl-C leaves it either here or
            # still the attempt's, never both.
            self._fd = fd
            return True

    def holds(self, fd: int) -> bool:
        """Whether ``fd`` was handed over, so the routine or ``abandon`` releases it."""
        with self._guard:
            return self._fd == fd

    def abandon(self) -> None:
        """Give the attempt up, releasing a descriptor already offered."""
        with self._guard:
            self._abandoned = True
            fd = self._fd
        if fd is not None:
            _release_file_lock(fd)


def _release_file_lock(fd: int) -> None:
    try:
        _unlock(fd)
    finally:
        os.close(fd)


def _attempt(lock_file: Path, holder: AttemptHolder) -> int | None:
    """Try the file lock once, on a new descriptor: the locked descriptor, or None if held.

    Until the holder holds the descriptor, the attempt releases it however it ends, a
    ``KeyboardInterrupt`` between taking the lock and handing it over included.
    """
    fd = os.open(lock_file, _LOCK_FILE_FLAGS, _PRIVATE_FILE)
    got = False
    try:
        _make_private(fd, lock_file)
        got = _try_lock(fd)
        if got and holder.offer(fd):
            return fd
    finally:
        if not holder.holds(fd):
            if got:
                _release_file_lock(fd)
            else:
                os.close(fd)
    return None


class _Held:
    """Both locks of ``locked``, released together, synchronously, once."""

    def __init__(self, fd: int, named: LockHandle) -> None:
        self._fd = fd
        self._named = named
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            _release_file_lock(self._fd)
        finally:
            self._named.release()


def _acquire_file_lock(lock_file: Path, holder: AttemptHolder) -> Routine[int]:
    while True:
        fd = yield from blocking(functools.partial(_attempt, lock_file, holder))
        if fd is not None:
            return fd
        yield from wait(LOCK_RETRY_SECONDS)


def locked(path: Path) -> Routine[LockHandle]:
    """Take the session file's two locks: the named lock, then the file lock.

    Missing directories are created first, as ``make_private_dirs`` does. While another holds
    the file lock, the routine waits ``LOCK_RETRY_SECONDS`` and tries again, with no bound.
    If it fails or is closed after taking the named lock, it releases what it has taken first.

    Args:
        path: The session file's absolute path.

    Returns:
        A handle whose ``release()`` frees both locks at once; release it in ``finally``.
    """
    yield from blocking(functools.partial(make_private_dirs, path.parent))
    # Built before the named lock: nothing may run between taking that lock and the ``try``
    # that releases it, or a Ctrl-C there would leave it held.
    holder = AttemptHolder()
    named = yield from lock(lock_name(path))
    try:
        fd = yield from _acquire_file_lock(path.with_name(f"{path.name}.lock"), holder)
        # Built inside the ``try``: a Ctrl-C before the handle holds the descriptor releases
        # it through the holder, rather than leaving it locked until the process exits.
        return _Held(fd, named)
    except BaseException:
        try:
            holder.abandon()
        finally:
            named.release()
        raise


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def load(path: Path, *, quiet: bool = False) -> Routine[SessionRecord | None]:
    """Read the session file, under ``locked``.

    Args:
        path: The session file.
        quiet: Whether to leave an unusable file unlogged, for a read before a save that
            replaces it.

    Returns:
        Its record; ``None`` when it is absent, or unusable, which one INFO record says,
        naming the file and none of its content, unless ``quiet``.
    """
    data = yield from blocking(functools.partial(_read, path))
    if data is None:
        return None
    record = decode(data)
    if record is None and not quiet:
        _logger.info("The stored session in %s can't be used", path)
    return record


def save(path: Path, record: SessionRecord) -> Routine[None]:
    """Write ``record`` to the session file with ``write_private``, under ``locked``.

    It first removes the new files earlier saves left beside the session file, killed between
    creating one and the replace: each holds a session's tokens, and under ``locked`` none is
    a save under way. ``write_private`` doesn't do this, since its other callers may hold no
    lock. A directory it can't list, or a file it can't remove, leaves the files, and the save
    goes on.

    Args:
        path: The session file.
        record: The session to store.
    """
    yield from blocking(functools.partial(_remove_left_over, path))
    yield from blocking(functools.partial(write_private, path, encode(record)))


def _remove_left_over(path: Path) -> None:
    # ``write_private``'s ``mkstemp`` puts eight random lower-case letters, digits or
    # underscores between the prefix and suffix it is given, so only its files match.
    left_over = re.compile(rf"\.{re.escape(path.name)}\.[a-z0-9_]{{8}}\.tmp")
    try:
        entries = list(path.parent.iterdir())
    except OSError:
        # The directory may not exist yet; ``write_private`` makes it, or raises.
        return
    for entry in entries:
        if left_over.fullmatch(entry.name):
            with contextlib.suppress(OSError):
                entry.unlink(missing_ok=True)


def failure_reason(error: OSError) -> str:
    """Say why a file operation of the store failed, for a log record.

    Only the operating system's text is used: an ``OSError`` raised with a message of its
    raiser's could hold anything, a token included.

    Args:
        error: The failure.

    Returns:
        ``error.strerror``, or the exception's class name when it has none.
    """
    return error.strerror or type(error).__name__
