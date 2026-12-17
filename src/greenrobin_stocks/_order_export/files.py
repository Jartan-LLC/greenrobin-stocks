"""Where an export's CSV goes, and the one callable that writes it.

Every function here is pure except the callables ``csv_locator`` and ``csv_saver``
return, where the export's disk work starts. Each routine passes each to
``blocking`` once: the CSV's location, with its folder's check and the target probe, before
its first read, so a missing folder, or a directory or FIFO at the path, raises before anything
is sent, and the write to that location after every read and every row, so a failed read writes
nothing. Both run off ``AsyncClient``'s event loop.
"""

import csv
import errno
import io
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from time import localtime

from greenrobin_stocks._core.files import replace_whole
from greenrobin_stocks._inputs.path_input import check_file_end, check_inside, existing_file_mode

# 3.4.16's month names under the default C locale, so a default file name matches a 3.x one;
# strftime's %b follows the process's locale.
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def csv_name(kind: str, file_name: str | os.PathLike[str] | None, now: float) -> Path:
    """Return the CSV's name: ``file_name`` with the suffix ``.csv``, or the dated default.

    The default, for ``None`` or a ``str`` that is ``""``, is
    ``<kind>_orders_<Mon-DD-YYYY>.csv`` from the local date of ``now``, in seconds since the
    epoch, with the English month abbreviation whatever the locale. Otherwise the last suffix
    of ``file_name`` is replaced by ``.csv``, or ``.csv`` is added when it has none. An
    ``os.PathLike`` of ``""`` names ``"."``, so it raises.

    Raises:
        ValueError: ``file_name`` holds a NUL character, has a root, a drive or a ``..``
            part, or has no name to put the suffix on: a last part that is empty, ``.`` or
            ``..``, such as ``"."``, a name ending in a separator, which ``Path`` would drop,
            or one ending in ``.csv`` alone, which would be named ``.csv.csv``.
    """
    if file_name is None or file_name == "":
        local = localtime(now)
        date = f"{_MONTHS[local.tm_mon - 1]}-{local.tm_mday:02d}-{local.tm_year}"
        return Path(f"{kind}_orders_{date}.csv")
    check_file_end("file_name", os.fspath(file_name), ".csv")
    name = Path(file_name)
    check_inside("file_name", name)
    return name.with_suffix(".csv")


def csv_locator(directory: str | os.PathLike[str], name: Path) -> Callable[[], Path]:
    """Return a callable that returns the CSV's absolute path, once it is checked.

    The callable resolves ``directory`` to an absolute path, which reads the file system,
    joins ``name`` to it, checks that the folder of the result is a directory, then probes the
    file there as ``existing_file_mode`` does and drops the mode. The path it returns is the
    one ``csv_saver`` writes, so the checks and the write agree; the write probes again, for a
    file changed in between.

    The callable raises ``FileNotFoundError`` when the folder doesn't exist or isn't a
    directory, and ``existing_file_mode``'s errors: ``IsADirectoryError`` for a directory at
    the path, an ``OSError`` for a FIFO or another file that isn't a regular file, and the
    open's own errors, such as ``PermissionError`` for a file the user can't write.
    """

    def locate() -> Path:
        target = Path(directory).resolve() / name
        if not target.parent.is_dir():
            folder = str(target.parent)
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), folder)
        existing_file_mode(target)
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
    is first probed (``existing_file_mode``): a directory raises ``IsADirectoryError``, another
    file that isn't a regular file an ``OSError``, and a regular one is opened for writing,
    without emptying it or blocking, so one the user can't write raises ``PermissionError``
    before anything is written. A symlink stays a link: the file it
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
        mode = existing_file_mode(target)
        replace_whole(Path(os.path.realpath(target)), data, mode)
        return target

    return save
