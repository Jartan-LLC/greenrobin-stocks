"""Private files: the one rule every file the library keeps for its caller follows.

A file is ``0600`` after every write and a directory the library creates ``0700``; an existing
directory's mode is kept. Reading one warns when it isn't private. The session file and the
official API's key file are written and read here. ``replace_whole`` is the same whole-file
replace for a file that isn't private, the CSV export's, which keeps the file's mode. The
functions are plain blocking functions: a routine runs them through the blocking effect.
"""

import contextlib
import logging
import os
import secrets
import stat
import sys
from pathlib import Path
from typing import Final

_PRIVATE_FILE: Final = 0o600
_PRIVATE_DIRECTORY: Final = 0o700
_READABLE_BY_OTHERS: Final = stat.S_IRGRP | stat.S_IROTH
# Elsewhere, Windows included, ``st_mode`` only mirrors the read-only flag and ``st_uid`` is 0.
_HAS_POSIX_MODES = os.name == "posix"
# A plain create's mode, before the umask.
_DEFAULT_FILE: Final = 0o666
_NEW_FILE: Final = (
    os.O_WRONLY
    | os.O_CREAT
    | os.O_EXCL
    | (os.O_BINARY if sys.platform == "win32" else os.O_NOFOLLOW)
)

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
    # The session store removes leftover temporaries by this name's shape.
    temporary = path.parent / f".{path.name}.{secrets.token_hex(4)}.tmp"
    # The create's 0600 goes through the umask, which can strip the owner's bits.
    _replace_from(path, data, temporary, _PRIVATE_FILE, _PRIVATE_FILE)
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


def replace_whole(path: Path, data: bytes, mode: int | None) -> None:
    """Replace the file at ``path`` whole with ``data``, giving it ``mode`` or the default one.

    A reader, or the file after a crash, holds the old content or the new, never part of it.
    The new content is written to a temporary file beside ``path``, synced and renamed over
    it. With ``mode``, the new file gets exactly those permission bits, with no umask
    applied; with ``None``, for a file that doesn't exist, it gets a plain create's mode,
    ``0666`` less the umask. The temporary file is never wider than that final mode while it
    holds content: it is created no wider than ``0600`` and set to ``mode`` before the first
    byte, or created with the default mode. On any failure, an interrupt included, ``path``
    keeps its old content, or stays absent, no temporary file is left, and the exception
    propagates. No directory is made and the directory isn't synced.

    Args:
        path: The file to write: the file a symlink resolves to, not the link.
        data: Its whole new content.
        mode: The existing file's permission bits, or ``None`` when there is none.

    Raises:
        OSError: The temporary file couldn't be created, written or renamed over ``path``;
            ``FileNotFoundError`` when the folder is gone, ``PermissionError`` when it
            refuses a new file.
    """
    temporary = path.parent / f".{path.name}.{secrets.token_hex(8)}.tmp"
    _replace_from(path, data, temporary, _DEFAULT_FILE if mode is None else _PRIVATE_FILE, mode)


def _replace_from(
    path: Path, data: bytes, temporary: Path, create_mode: int, mode: int | None
) -> None:
    """Create ``temporary`` with ``create_mode``, write ``data``, sync it and rename it to ``path``.

    ``mode``, when given, is set before the first byte is written. On any failure, an interrupt
    right after the create included, the temporary file is removed and the exception
    propagates; a file already holding ``temporary``'s name is someone else's and is kept.
    """
    try:
        with os.fdopen(os.open(temporary, _NEW_FILE, create_mode), "wb") as file:
            # By path: ``os.fchmod`` doesn't exist on Windows before 3.13.
            if mode is not None:
                temporary.chmod(mode)
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    except FileExistsError:
        # Only the exclusive create raises it: the name was taken, so the file isn't ours.
        raise
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def read_private(path: Path, *, quiet: bool = False) -> bytes:
    """Read the file at ``path`` whole, logging one WARNING when it isn't private to the user.

    Where the platform has POSIX modes, a file group or others can read, or one the effective
    user doesn't own, logs a WARNING naming the file and advising the user to own it and run
    ``chmod 600`` on it; the file's mode and owner are left as they are, and it is still read.
    The mode and owner are those of the descriptor the content is read from.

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
