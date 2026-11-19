"""Factories for the made-up wheels and sdists the reproducibility check's tests compare."""

import gzip
import io
import stat
import tarfile
import time
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

WHEEL = "demo-1.0-py3-none-any.whl"
SDIST = "demo-1.0.tar.gz"
EPOCH_1980 = 315_532_800


@dataclass(frozen=True)
class Member:
    """One file inside a made-up archive."""

    path: str
    data: bytes = b"content\n"
    mtime: int = EPOCH_1980
    mode: int = 0o644


DEFAULT_MEMBERS = (
    Member("demo/__init__.py", b'"""Demo."""\n'),
    Member("demo/core.py", b"VALUE = 1\n"),
)


def write_wheel(path: Path, members: Sequence[Member] = DEFAULT_MEMBERS) -> Path:
    """Write a zip at ``path`` holding ``members`` in the given order."""
    with zipfile.ZipFile(path, "w") as archive:
        for member in members:
            info = zipfile.ZipInfo(member.path, date_time=time.gmtime(member.mtime)[:6])
            info.external_attr = (stat.S_IFREG | member.mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, member.data)
    return path


def write_sdist(
    path: Path, members: Sequence[Member] = DEFAULT_MEMBERS, *, gzip_mtime: int = 0
) -> Path:
    """Write a gzip-compressed tar at ``path`` holding ``members`` in the given order."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for member in members:
            info = tarfile.TarInfo(member.path)
            info.size = len(member.data)
            info.mtime = member.mtime
            info.mode = member.mode
            archive.addfile(info, io.BytesIO(member.data))
    with (
        path.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=gzip_mtime) as compressed,
    ):
        compressed.write(buffer.getvalue())
    return path


def write_build(
    directory: Path,
    *,
    wheel: Sequence[Member] = DEFAULT_MEMBERS,
    sdist: Sequence[Member] = DEFAULT_MEMBERS,
    gzip_mtime: int = 0,
) -> Path:
    """Write one build's output: ``WHEEL`` and ``SDIST`` under ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    write_wheel(directory / WHEEL, wheel)
    write_sdist(directory / SDIST, sdist, gzip_mtime=gzip_mtime)
    return directory
