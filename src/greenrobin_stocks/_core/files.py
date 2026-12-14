"""Private files: the one rule every file the library keeps for its caller follows.

A file is ``0600`` after every write and a directory the library creates ``0700``; an existing
directory's mode is kept. Reading one warns when it isn't private. The session file and the
official API's key file are written and read here. The functions are plain blocking
functions: a routine runs them through the blocking effect.
"""

import contextlib
import logging
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Final

_PRIVATE_FILE: Final = 0o600
_PRIVATE_DIRECTORY: Final = 0o700
_READABLE_BY_OTHERS: Final = stat.S_IRGRP | stat.S_IROTH
# Elsewhere, Windows included, ``st_mode`` only mirrors the read-only flag and ``st_uid`` is 0.
_HAS_POSIX_MODES = os.name == "posix"

_logger = logging.getLogger(__name__)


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

    Missing directories are made as ``make_private_dirs`` makes them. A reader, or the file
    after a crash, holds the old content or the new, never part of it, with the new file's
    mode whatever the old one's was. On a failure ``path`` keeps its old content and no
    temporary file is left. Except on Windows, the directory is synced too, where the file
    system allows it, so the replace survives a power loss.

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


def read_private(path: Path, *, quiet: bool = False) -> bytes:
    """Read the file at ``path`` whole, logging one WARNING when it isn't private to the user.

    Where the platform has POSIX modes, a file group or others can read, or one the effective
    user doesn't own, logs a WARNING naming the file, which applies and ``chmod 600``, and is
    still read. The mode and owner are those of the descriptor the content is read from.

    Args:
        path: The file to read.
        quiet: Whether to skip the check, for a read before a write that leaves the file
            ``0600``.

    Returns:
        The file's content.

    Raises:
        OSError: The file couldn't be read; ``FileNotFoundError`` when there is none.
    """
    with path.open("rb") as file:
        if _HAS_POSIX_MODES and not quiet:
            _warn_unless_private(path, os.fstat(file.fileno()))
        return file.read()


def _warn_unless_private(path: Path, status: os.stat_result) -> None:
    exposures: list[str] = []
    if status.st_mode & _READABLE_BY_OTHERS:
        exposures.append("readable by group or others")
    if status.st_uid != os.geteuid():
        exposures.append("not owned by the effective user")
    if exposures:
        _logger.warning(
            "%s is %s, so others may read what it holds: make it yours and run chmod 600 on it",
            path,
            " and ".join(exposures),
        )
