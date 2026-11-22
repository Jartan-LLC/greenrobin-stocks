"""Where an export's CSV goes, and the one callable that writes it.

Every function here is pure except the callable ``csv_saver`` returns, which is the only
code of the export that touches the disk. Each routine passes it to ``blocking`` once, after
every read and every row, so a failed read writes nothing and the write runs off
``AsyncClient``'s event loop.
"""

import csv
import datetime
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

from greenrobin_stocks._documents._paths import check_inside

# 3.4.16's month names under the default C locale; strftime's %b follows the process's locale.
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def check_file_name(value: object) -> str | os.PathLike[str] | None:
    """Return ``value`` when it is ``None``, a ``str`` or an ``os.PathLike``.

    Raises:
        TypeError: It is anything else.
    """
    if value is not None and not isinstance(value, str | os.PathLike):
        msg = f"file_name must be a str, an os.PathLike or None, not {type(value).__name__}"
        raise TypeError(msg)
    return cast("str | os.PathLike[str] | None", value)


def csv_name(kind: str, file_name: str | os.PathLike[str] | None, now: float) -> Path:
    """Return the CSV's name: ``file_name`` with the suffix ``.csv``, or the dated default.

    The default, for ``None`` or ``""``, is ``<kind>_orders_<Mon-DD-YYYY>.csv`` from the
    local date of ``now``, in seconds since the epoch, with the English month abbreviation
    whatever the locale. Otherwise the last suffix of
    ``file_name`` is replaced by ``.csv``, or ``.csv`` is added when it has none.

    Raises:
        ValueError: ``file_name`` has a root, a drive or a ``..`` part, or no name to put the
            suffix on, such as ``"."``.
    """
    if file_name is None or file_name == "":
        local = datetime.datetime.fromtimestamp(now, tz=datetime.UTC).astimezone()
        date = f"{_MONTHS[local.month - 1]}-{local.day:02d}-{local.year}"
        return Path(f"{kind}_orders_{date}.csv")
    name = Path(file_name)
    check_inside("file_name", name)
    return name.with_suffix(".csv")


def csv_saver(
    directory: str | os.PathLike[str],
    name: Path,
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
) -> Callable[[], Path]:
    """Return a callable that writes the CSV under ``directory`` and returns its path.

    The callable resolves ``directory`` to an absolute path, which reads the file system,
    joins ``name`` to it, replaces any file there with ``header`` then ``rows`` in
    ``csv.writer``'s default dialect, UTF-8, and returns that path. It creates no
    directory: a missing one raises ``FileNotFoundError``. The file is emptied when opened, so
    a write that fails part-way, on a full disk say, leaves it partial.
    """

    def save() -> Path:
        target = Path(directory).resolve() / name
        with target.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(header)
            writer.writerows(rows)
        return target

    return save
