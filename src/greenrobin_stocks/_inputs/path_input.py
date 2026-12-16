"""The checks on a path a caller passes, and the probe of the file a save replaces.

Owned by no slot: the document downloads and the completed-orders export call them. Each
saves under a directory the caller names; each checks that directory, and any name the caller
gives or a download URL holds, before its first request, so a refused path sends nothing.
``download_all_documents`` checks the names it builds from the listed documents after the list
read, before any download.

The probe, ``existing_file_mode``, is what both saves call on the file they are about to
replace: it refuses anything but a regular file, without blocking, and returns the mode the
replacement keeps. It is the one function here that reads the disk, so its callers run it in
``blocking``, off ``AsyncClient``'s event loop.
"""

import errno
import os
import stat
import sys
from pathlib import Path, PurePath
from typing import cast

_SEPARATORS = tuple(separator for separator in (os.sep, os.altsep) if separator)
# Opens an existing file for writing without creating or emptying it. O_NONBLOCK makes the open
# of a FIFO raise instead of waiting for a reader.
_EXISTING_FILE = (
    os.O_WRONLY
    | (os.O_BINARY if sys.platform == "win32" else 0)
    | (os.O_NONBLOCK if sys.platform != "win32" else 0)
)


def _path_text(value: object) -> str | None:
    """Return the text ``value`` names: itself as a ``str``, or an ``os.PathLike``'s ``str``.

    ``None`` when it is neither, an ``os.PathLike`` of ``bytes`` included.
    """
    path = value
    if isinstance(value, os.PathLike):
        path = cast("os.PathLike[str]", value).__fspath__()
    return path if isinstance(path, str) else None


def check_directory(parameter: str, value: object) -> str | os.PathLike[str]:
    """Return ``value`` when it is a non-empty ``str``, or an ``os.PathLike`` of one.

    Raises:
        TypeError: ``value`` is neither, an ``os.PathLike`` of ``bytes`` included.
        ValueError: ``value`` is empty, or holds a NUL character, which no path can hold. The
            message doesn't echo the value.
    """
    path = _path_text(value)
    if path is None:
        msg = f"{parameter} must be a str or an os.PathLike of str, not {type(value).__name__}"
        raise TypeError(msg)
    if not path:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    _check_no_nul(parameter, path)
    return cast("str | os.PathLike[str]", value)


def check_file_name(value: object) -> str | os.PathLike[str] | None:
    """Return ``value`` when it is ``None``, a ``str`` or an ``os.PathLike`` of one.

    Raises:
        TypeError: It is anything else, an ``os.PathLike`` of ``bytes`` included.
    """
    if value is not None and _path_text(value) is None:
        msg = f"file_name must be a str, an os.PathLike of str or None, not {type(value).__name__}"
        raise TypeError(msg)
    return cast("str | os.PathLike[str] | None", value)


def _is_inside(name: PurePath) -> bool:
    """Return whether ``name`` names a file inside the directory it is joined to.

    A name with a root or a drive (``/tmp/x``, ``C:x``) replaces the directory when joined,
    and a ``..`` part climbs out of it, so either makes it ``False``; any ``..`` part does,
    even one that stays inside. Folders below the directory are allowed. ``name``'s flavour
    decides what a separator and a drive are, so a backslash splits a name on Windows only.
    """
    return not name.anchor and ".." not in name.parts


def check_inside(parameter: str, name: PurePath) -> None:
    """Refuse a file name that ``_is_inside`` refuses. The message doesn't echo the name.

    Raises:
        ValueError: ``name`` has a root, a drive or a ``..`` part.
    """
    if not _is_inside(name):
        msg = f"{parameter} must name a file inside the directory: no root, drive or '..' part"
        raise ValueError(msg)


def check_file_end(parameter: str, name: str, suffix: str) -> None:
    """Refuse a name no file can have, or with no file name before ``suffix``.

    That is a name holding a NUL character, one ending in a separator, one whose last part is
    ``suffix`` alone in any letter case, such as ``.pdf``, or one whose last part is empty,
    ``.`` or ``..``, such as ``""``, ``"."``, ``"a/."`` or ``"a/.."``: none names the file the
    caller means. The message doesn't echo the name.

    Raises:
        ValueError: ``name`` holds a NUL character, ends in a separator, or its last part is
            ``suffix``, empty, ``.`` or ``..``.
    """
    _check_no_nul(parameter, name)
    if name.endswith(_SEPARATORS):
        msg = f"{parameter} must end in a file name, not a separator"
        raise ValueError(msg)
    # From the text, not PurePath, which drops a trailing "." part: "x/." would read as "x".
    last = name
    for separator in _SEPARATORS:
        last = last.rsplit(separator, 1)[-1]
    if last.lower() == suffix:
        msg = f"{parameter} must end in a file name, not just '{suffix}'"
        raise ValueError(msg)
    if last in {"", ".", ".."}:
        msg = f"{parameter} must end in a file name: its last part is empty, '.' or '..'"
        raise ValueError(msg)


def existing_file_mode(target: Path) -> int | None:
    """Return the permission bits of the file a save at ``target`` replaces, or ``None``.

    ``target`` is followed through symlinks. Only a regular file is opened, for writing,
    without creating, emptying or blocking, so the open raises the write's own errors, such as
    ``PermissionError`` for a file the user can't write, before anything is written. The open
    is non-blocking where the platform has ``O_NONBLOCK``, and the file it opens is checked
    again, so a FIFO put at ``target`` after the check raises too. A missing file whose folder
    exists, a dangling symlink's included, is ``None``.

    Raises:
        FileNotFoundError: ``target``'s folder doesn't exist.
        IsADirectoryError: ``target`` is a directory.
        OSError: ``target`` is a FIFO, a socket, a device or another file that isn't a
            regular file, with a message that holds no path; or the open's own error.
    """
    try:
        _check_regular(target.stat().st_mode, target)
        descriptor = os.open(target, _EXISTING_FILE)
    except FileNotFoundError:
        if not Path(os.path.realpath(target)).parent.is_dir():
            raise
        return None
    try:
        mode = os.fstat(descriptor).st_mode
        _check_regular(mode, target)
        return stat.S_IMODE(mode)
    finally:
        os.close(descriptor)


def _check_no_nul(parameter: str, path: str) -> None:
    if "\0" in path:
        msg = f"{parameter} must not hold a NUL character"
        raise ValueError(msg)


def _check_regular(mode: int, target: Path) -> None:
    if stat.S_ISDIR(mode):
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(target))
    if not stat.S_ISREG(mode):
        # No path: download_all_documents' file name holds Robinhood's type and id.
        msg = "the file to replace isn't a regular file: only a regular file is replaced"
        raise OSError(msg)
