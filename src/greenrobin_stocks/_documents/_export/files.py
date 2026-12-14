"""Where an export's CSV goes, and the one callable that writes it.

Every function here is pure except the callables ``csv_locator`` and ``csv_saver``
return, where the export's disk work starts. Each routine passes each to
``blocking`` once: the CSV's location, with its folder's check, before its first read, so
a missing folder raises before anything is sent, and the write to that location after
every read and every row, so a failed read writes nothing. Both run off ``AsyncClient``'s
event loop.
"""

import csv
import datetime
import errno
import io
import os
import stat
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

from greenrobin_stocks._core.files import replace_whole
from greenrobin_stocks._documents._paths import check_file_end, check_inside, path_text

# 3.4.16's month names under the default C locale; strftime's %b follows the process's locale.
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_EXISTING_FILE = os.O_WRONLY | (os.O_BINARY if sys.platform == "win32" else 0)


def check_file_name(value: object) -> str | os.PathLike[str] | None:
    """Return ``value`` when it is ``None``, a ``str`` or an ``os.PathLike`` of one.

    Raises:
        TypeError: It is anything else, an ``os.PathLike`` of ``bytes`` included.
    """
    if value is not None and path_text(value) is None:
        msg = f"file_name must be a str, an os.PathLike of str or None, not {type(value).__name__}"
        raise TypeError(msg)
    return cast("str | os.PathLike[str] | None", value)


def csv_name(kind: str, file_name: str | os.PathLike[str] | None, now: float) -> Path:
    """Return the CSV's name: ``file_name`` with the suffix ``.csv``, or the dated default.

    The default, for ``None`` or a ``str`` that is ``""``, is
    ``<kind>_orders_<Mon-DD-YYYY>.csv`` from the local date of ``now``, in seconds since the
    epoch, with the English month abbreviation whatever the locale. Otherwise the last suffix
    of ``file_name`` is replaced by ``.csv``, or ``.csv`` is added when it has none. An
    ``os.PathLike`` of ``""`` names ``"."``, so it raises.

    Raises:
        ValueError: ``file_name`` has a root, a drive or a ``..`` part, or no name to put the
            suffix on: ``"."``, a name ending in a separator, which ``Path`` would drop, or
            one ending in ``.csv`` alone, which would be named ``.csv.csv``.
    """
    if file_name is None or file_name == "":
        local = datetime.datetime.fromtimestamp(now, tz=datetime.UTC).astimezone()
        date = f"{_MONTHS[local.month - 1]}-{local.day:02d}-{local.year}"
        return Path(f"{kind}_orders_{date}.csv")
    check_file_end("file_name", os.fspath(file_name), ".csv")
    name = Path(file_name)
    check_inside("file_name", name)
    return name.with_suffix(".csv")


def csv_locator(directory: str | os.PathLike[str], name: Path) -> Callable[[], Path]:
    """Return a callable that returns the CSV's absolute path, once its folder is checked.

    The callable resolves ``directory`` to an absolute path, which reads the file system,
    joins ``name`` to it, and checks that the folder of the result is a directory. The path
    it returns is the one ``csv_saver`` writes, so the check and the write agree.

    The callable raises ``FileNotFoundError`` when the folder doesn't exist or isn't a
    directory.
    """

    def locate() -> Path:
        target = Path(directory).resolve() / name
        if not target.parent.is_dir():
            folder = str(target.parent)
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), folder)
        return target

    return locate


def csv_saver(
    target: Path, header: Sequence[str], rows: Sequence[Sequence[str]]
) -> Callable[[], Path]:
    """Return a callable that writes the CSV at ``target`` and returns ``target``.

    The callable replaces any file at ``target`` with ``header`` then ``rows`` in
    ``csv.writer``'s default dialect, UTF-8. It encodes the whole CSV before opening
    ``target``, so a cell that can't be encoded, such as a lone surrogate, raises
    ``UnicodeEncodeError`` with ``target`` untouched. It creates no directory: a folder that
    went away after ``csv_locator``'s check raises ``FileNotFoundError``.

    The file is replaced whole, through ``replace_whole``: a write that fails, on a full disk
    or by an interrupt say, leaves the previous file as it was, or no file. A file already at
    ``target`` keeps its permission bits, and a new one gets a plain create's mode. The file
    is first opened for writing, without emptying it, so one the user can't write raises
    ``PermissionError`` before anything is written. A symlink stays a link: the file it
    names is replaced. Since the new file is written beside the old and renamed over it, the
    folder must accept a new file, a hard link to the old file keeps the old content, and the
    new file belongs to the user writing it.
    """

    def save() -> Path:
        text = io.StringIO(newline="")
        writer = csv.writer(text)
        writer.writerow(header)
        writer.writerows(rows)
        data = text.getvalue().encode("utf-8")
        mode = _existing_mode(target)
        replace_whole(Path(os.path.realpath(target)), data, mode)
        return target

    return save


def _existing_mode(target: Path) -> int | None:
    """Return the permission bits of the file ``target`` names, or ``None`` when there is none.

    The file is opened as a plain write opens it, following symlinks, without creating or
    emptying it, so each error it raises is that write's. A missing file whose folder exists,
    a dangling symlink's included, is ``None``; a missing folder raises ``FileNotFoundError``.
    """
    try:
        fd = os.open(target, _EXISTING_FILE)
    except FileNotFoundError:
        if not Path(os.path.realpath(target)).parent.is_dir():
            raise
        return None
    try:
        return stat.S_IMODE(os.fstat(fd).st_mode)
    finally:
        os.close(fd)
