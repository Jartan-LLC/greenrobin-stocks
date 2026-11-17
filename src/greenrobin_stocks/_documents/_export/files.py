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


def check_dir_path(value: object) -> str | os.PathLike[str]:
    """Return ``value`` when it is a ``str`` or an ``os.PathLike``.

    Raises:
        TypeError: It is anything else.
    """
    if not isinstance(value, str | os.PathLike):
        msg = f"dir_path must be a str or an os.PathLike, not {type(value).__name__}"
        raise TypeError(msg)
    # isinstance can't check os.PathLike's type argument; Path() refuses a bytes one.
    return cast("str | os.PathLike[str]", value)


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
    local date of ``now``, in seconds since the epoch. Otherwise the last suffix of
    ``file_name`` is replaced by ``.csv``, or ``.csv`` is added when it has none.

    Raises:
        ValueError: ``file_name`` has no name to put the suffix on, such as ``"."``.
    """
    if file_name is None or file_name == "":
        local = datetime.datetime.fromtimestamp(now, tz=datetime.UTC).astimezone()
        date = local.strftime("%b-%d-%Y")
        return Path(f"{kind}_orders_{date}.csv")
    return Path(file_name).with_suffix(".csv")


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
    directory: a missing one raises ``FileNotFoundError``.
    """

    def save() -> Path:
        target = Path(directory).resolve() / name
        with target.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(header)
            writer.writerows(rows)
        return target

    return save
