"""The session file's locks: the only code that touches the lock file.

``locked`` takes two locks, in one order: the named lock, which serialises the clients of one
kind in this process, then the file lock on ``<session file>.lock``, which serialises
processes and a ``Client`` beside an ``AsyncClient``. It returns a ``HeldFile``, which the
store's ``load`` and ``save`` take, so neither can be called without the locks. The handle
releases both synchronously, because a routine closed on cancellation runs its ``finally``
where it can't yield an effect.

While this process holds a lock file's lock, no other descriptor of that file is opened in the
process. Where the platform's lock belongs to the process rather than to the descriptor
(``fcntl`` record locks, as NFS emulates ``flock`` and as some systems implement it), a second
descriptor would be granted the lock the first holds, and closing it would release the first's.
Two clients may name one file through different paths, such as a symlinked directory, so the
bookkeeping that keeps this (the held lock files, their guards, the named lock) keys the file in
its resolved directory, resolved at each acquisition. The path a client opens, holds and names in
an error stays the one it was given.
"""

import functools
import os
import sys
import threading
import weakref
from pathlib import Path
from typing import Final, NamedTuple

from greenrobin_stocks._core import LockHandle, Routine, blocking, lock, make_private_dirs, wait

# The lock file holds nothing, but is kept private as every file of the library is.
_PRIVATE_FILE: Final = 0o600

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


# The wait between two tries at a file lock another process or client holds, in seconds.
LOCK_RETRY_SECONDS: Final = 0.1


class LockFile(NamedTuple):
    """A session file's lock file, as its client named it and as the bookkeeping keys it."""

    path: Path
    """The path the client gave, with the lock file's name: the one opened and named in errors."""
    key: Path
    """The lock file in its resolved directory: one per file, whatever path names the directory."""


# The lock files this process holds the file lock on, by key. A lock file's guard spans each
# attempt and each release on it, so a release closes its descriptor before any attempt opens a
# new one; one guard per file keeps a slow open of one file (a hung NFS mount) from holding up
# another file's release. Only operations on one file need excluding each other, and its guard
# does that. The guards are held weakly, as the driver's named locks are: an attempt or release
# keeps its file's guard alive, so concurrent ones share it, and a file no one is locking has none.
_held_lock_files: set[Path] = set()
_guards_lock = threading.Lock()
_guards: weakref.WeakValueDictionary[Path, threading.RLock] = weakref.WeakValueDictionary()


def _guard(lock_file: Path) -> threading.RLock:
    with _guards_lock:
        found = _guards.get(lock_file)
        if found is None:
            found = _guards[lock_file] = threading.RLock()
        return found


def lock_name(session_file: Path) -> str:
    """Return the lock name for ``session_file``, one per file in the process.

    ``locked`` passes the file in its resolved directory, so every name a client gives the file
    shares one lock.
    """
    return f"greenrobin_stocks._sessions:{session_file}"


class AttemptHolder:
    """Where a file-lock attempt leaves the descriptor it locked, for the routine to take.

    An ``AsyncClient`` task cancelled while an attempt runs on a worker thread never receives
    the attempt's result. ``blocking`` waits for the attempt to end before the cancellation
    reaches the routine, so the attempt has already left its descriptor here, and the routine's
    ``abandon`` releases it. An ``abandon`` that comes before the offer makes ``offer`` refuse,
    and the attempt then unlocks and closes its own descriptor. Without this, one cancellation
    would keep the file locked for every sharer until the process exits.
    """

    def __init__(self, lock_file: LockFile) -> None:
        """Start empty and not abandoned, for the attempts on ``lock_file``."""
        self._lock_file = lock_file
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
            _release_file_lock(fd, self._lock_file)


def _release_file_lock(fd: int, lock_file: LockFile) -> None:
    with _guard(lock_file.key):
        try:
            _unlock(fd)
        finally:
            _held_lock_files.discard(lock_file.key)
            os.close(fd)


def _attempt(lock_file: LockFile, holder: AttemptHolder) -> int | None:
    """Try the file lock once, on a new descriptor: the locked descriptor, or None if held.

    While another client of this process holds the lock, the attempt returns None without
    opening the file. Until the holder holds the descriptor, the attempt releases it however
    it ends, a ``KeyboardInterrupt`` between taking the lock and handing it over included.
    """
    with _guard(lock_file.key):
        if lock_file.key in _held_lock_files:
            return None
        fd = os.open(lock_file.path, _LOCK_FILE_FLAGS, _PRIVATE_FILE)
        got = False
        try:
            _make_private(fd, lock_file.path)
            got = _try_lock(fd)
            if got:
                _held_lock_files.add(lock_file.key)
                if holder.offer(fd):
                    return fd
        finally:
            if not holder.holds(fd):
                if got:
                    _release_file_lock(fd, lock_file)
                else:
                    os.close(fd)
    return None


class HeldFile:
    """Both locks of ``locked`` on one session file, released together, synchronously, once."""

    def __init__(self, path: Path, lock_file: LockFile, fd: int, named: LockHandle) -> None:
        """Hold the locks ``locked`` took.

        Args:
            path: The session file's absolute path, as the client gave it.
            lock_file: Its lock file.
            fd: The locked descriptor of the lock file.
            named: The file's named lock.
        """
        self._path = path
        self._lock_file = lock_file
        self._fd = fd
        self._named = named
        self._released = False

    @property
    def path(self) -> Path:
        """The session file these locks are for."""
        return self._path

    def release(self) -> None:
        """Release both locks, the file lock first; a second call does nothing."""
        if self._released:
            return
        self._released = True
        try:
            _release_file_lock(self._fd, self._lock_file)
        finally:
            self._named.release()


def _in_resolved_directory(path: Path) -> Path:
    """Create ``path``'s missing directories, then return ``path`` in its resolved directory.

    Only the directory is resolved: a lock file planted as a symlink then still fails the open,
    rather than moving the key to its target.
    """
    make_private_dirs(path.parent)
    return path.parent.resolve() / path.name


def _acquire_file_lock(lock_file: LockFile, holder: AttemptHolder) -> Routine[int]:
    while True:
        fd = yield from blocking(functools.partial(_attempt, lock_file, holder))
        if fd is not None:
            return fd
        yield from wait(LOCK_RETRY_SECONDS)


def locked(path: Path) -> Routine[HeldFile]:
    """Take the session file's two locks: the named lock, then the file lock.

    Missing directories are created first, as ``make_private_dirs`` does. While another holds
    the file lock, the routine waits ``LOCK_RETRY_SECONDS`` and tries again, with no bound.
    If it fails or is closed after taking the named lock, it releases what it has taken first.

    Args:
        path: The session file's absolute path.

    Returns:
        The held file, which ``load`` and ``save`` take; its ``release()`` frees both locks at
        once. Release it in ``finally``.
    """
    resolved = yield from blocking(functools.partial(_in_resolved_directory, path))
    # Built before the named lock: on ``AsyncClient`` only the ``try`` below releases it, so
    # nothing may raise between taking it and that ``try``. (``Client``'s driver releases a
    # named lock its routine never released, however the run ends.)
    lock_file = LockFile(
        path.with_name(f"{path.name}.lock"), resolved.with_name(f"{resolved.name}.lock")
    )
    holder = AttemptHolder(lock_file)
    named = yield from lock(lock_name(resolved))
    try:
        fd = yield from _acquire_file_lock(lock_file, holder)
        # Built inside the ``try``: a Ctrl-C before the handle holds the descriptor releases
        # it through the holder, rather than leaving it locked until the process exits.
        return HeldFile(path, lock_file, fd, named)
    except BaseException:
        try:
            holder.abandon()
        finally:
            named.release()
        raise
