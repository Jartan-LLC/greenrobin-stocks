"""The input checks the slot's sub-packages share: a text, a directory, a file name.

The document downloads and the CSV export each save under a directory the caller names. They
check that directory, and any name the caller gives or a download URL holds, before their first
request, so a refused path sends nothing. ``download_all_documents`` checks the names it builds
from the listed documents after the list read, before any download.
"""

import os
from pathlib import PurePath
from typing import cast

_SEPARATORS = tuple(separator for separator in (os.sep, os.altsep) if separator)


def check_text(parameter: str, value: object) -> str:
    """Return ``value`` unchanged when it is a non-empty ``str``; it isn't trimmed.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty.
    """
    if not isinstance(value, str):
        msg = f"{parameter} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return value


def check_optional_text(parameter: str, value: object) -> str | None:
    """Return ``value`` when it is ``None`` or a non-empty ``str``; it isn't trimmed.

    Raises:
        TypeError: ``value`` is neither ``None`` nor a ``str``.
        ValueError: ``value`` is empty.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"{parameter} must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return value


def path_text(value: object) -> str | None:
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
        ValueError: ``value`` is empty.
    """
    path = path_text(value)
    if path is None:
        msg = f"{parameter} must be a str or an os.PathLike of str, not {type(value).__name__}"
        raise TypeError(msg)
    if not path:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return cast("str | os.PathLike[str]", value)


def check_file_name(value: object) -> str | os.PathLike[str] | None:
    """Return ``value`` when it is ``None``, a ``str`` or an ``os.PathLike`` of one.

    Raises:
        TypeError: It is anything else, an ``os.PathLike`` of ``bytes`` included.
    """
    if value is not None and path_text(value) is None:
        msg = f"file_name must be a str, an os.PathLike of str or None, not {type(value).__name__}"
        raise TypeError(msg)
    return cast("str | os.PathLike[str] | None", value)


def is_inside(name: PurePath) -> bool:
    """Return whether ``name`` names a file inside the directory it is joined to.

    A name with a root or a drive (``/tmp/x``, ``C:x``) replaces the directory when joined,
    and a ``..`` part climbs out of it, so either makes it ``False``; any ``..`` part does,
    even one that stays inside. Folders below the directory are allowed. ``name``'s flavour
    decides what a separator and a drive are, so a backslash splits a name on Windows only.
    """
    return not name.anchor and ".." not in name.parts


def check_inside(parameter: str, name: PurePath) -> None:
    """Refuse a file name that ``is_inside`` refuses. The message doesn't echo the name.

    Raises:
        ValueError: ``name`` has a root, a drive or a ``..`` part.
    """
    if not is_inside(name):
        msg = f"{parameter} must name a file inside the directory: no root, drive or '..' part"
        raise ValueError(msg)


def check_file_end(parameter: str, name: str, suffix: str) -> None:
    """Refuse a name with no file name before ``suffix``. The message doesn't echo the name.

    That is a name ending in a separator, or whose last part is ``suffix`` alone in any
    letter case, such as ``.pdf``: neither names the file the caller means.

    Raises:
        ValueError: ``name`` ends in a separator, or its last part is ``suffix``.
    """
    if name.endswith(_SEPARATORS):
        msg = f"{parameter} must end in a file name, not a separator"
        raise ValueError(msg)
    if PurePath(name).name.lower() == suffix:
        msg = f"{parameter} must end in a file name, not just '{suffix}'"
        raise ValueError(msg)
