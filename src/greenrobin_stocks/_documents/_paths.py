"""The directory and file-name checks shared by the slot's two disk writers.

The document downloads and the CSV export each save under a directory the caller names, and
run these checks before their first request, so a refused path sends nothing.
"""

import os
from pathlib import PurePath
from typing import cast


def check_directory(parameter: str, value: object) -> str | os.PathLike[str]:
    """Return ``value`` when it is a non-empty ``str``, or an ``os.PathLike`` of one.

    Raises:
        TypeError: ``value`` is neither, an ``os.PathLike`` of ``bytes`` included.
        ValueError: ``value`` is empty.
    """
    kind = type(value).__name__
    path = value
    if isinstance(value, os.PathLike):
        path = cast("os.PathLike[str]", value).__fspath__()
    if not isinstance(path, str):
        msg = f"{parameter} must be a str or an os.PathLike of str, not {kind}"
        raise TypeError(msg)
    if not path:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return cast("str | os.PathLike[str]", value)


def check_inside(parameter: str, name: PurePath) -> None:
    """Refuse a file name that would place its file outside the directory it is joined to.

    A name with a root or a drive (``/tmp/x``, ``C:x``) replaces the directory when joined,
    and a ``..`` part climbs out of it. Folders below the directory are allowed. ``name``'s
    flavour decides what a separator and a drive are, so a backslash splits a name on
    Windows only. The message doesn't echo the name.

    Raises:
        ValueError: ``name`` has a root, a drive or a ``..`` part.
    """
    if name.anchor or ".." in name.parts:
        msg = f"{parameter} must name a file inside the directory: no root, drive or '..' part"
        raise ValueError(msg)
