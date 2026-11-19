"""Compare the wheel and sdist of two builds, naming every difference.

The reproducibility check (``tests.reproducible_build.check``) builds the project twice and
hands both output directories to :func:`compare_builds`. It compares the artifact set, then
each artifact's bytes, then, for an artifact whose bytes differ, its members by path, and
finally says when the bytes differ but no member does. Standard library only.
"""

import gzip
import tarfile
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

BUILDS = ("first build", "second build")
WHEEL_SUFFIX = ".whl"
SDIST_SUFFIX = ".tar.gz"
# uv writes this into every output directory; it is uv's, not a build artifact.
UV_MARKER = ".gitignore"

ZIP_FIELDS = ("date_time", "external_attr", "compress_type", "extra", "comment", "create_system")
TAR_FIELDS = ("mtime", "mode", "type", "linkname", "uid", "gid", "uname", "gname", "pax_headers")
READ_ERRORS = (
    zipfile.BadZipFile,
    tarfile.TarError,
    gzip.BadGzipFile,
    zlib.error,
    EOFError,
    OSError,
)

Members = dict[str, tuple[bytes, dict[str, object]]]
T = TypeVar("T")


def artifact_names(directory: Path) -> list[str]:
    """Return the names of the files a build wrote to ``directory``, sorted.

    Args:
        directory: A build's output directory.

    Returns:
        Every entry's name except uv's ``.gitignore`` marker.
    """
    return sorted(entry.name for entry in directory.iterdir() if entry.name != UV_MARKER)


def compare_builds(first: Path, second: Path) -> list[str]:
    """Compare two builds' output directories.

    Args:
        first: The first build's output directory.
        second: The second build's output directory.

    Returns:
        One line per difference, wheel before sdist and paths sorted; empty when both
        directories hold the same one wheel and one sdist, byte for byte.
    """
    names = (artifact_names(first), artifact_names(second))
    if not _one_wheel_and_one_sdist(names[0]) or names[0] != names[1]:
        return [
            f"artifact set: the first build produced {_listing(names[0])} and the second "
            f"build produced {_listing(names[1])}; each must produce the same one wheel and "
            "one sdist"
        ]
    lines: list[str] = []
    for name in sorted(names[0], key=lambda name: not name.endswith(WHEEL_SUFFIX)):
        lines += _compare_artifact(name, first / name, second / name)
    return lines


def _one_wheel_and_one_sdist(names: list[str]) -> bool:
    wheels = [name for name in names if name.endswith(WHEEL_SUFFIX)]
    sdists = [name for name in names if name.endswith(SDIST_SUFFIX)]
    return len(wheels) == 1 and len(sdists) == 1 and len(names) == 2


def _listing(names: list[str]) -> str:
    return ", ".join(names) if names else "no file"


def _compare_artifact(name: str, first: Path, second: Path) -> list[str]:
    contents, lines = _read_both(name, (first, second), Path.read_bytes)
    if lines or contents[0] == contents[1]:
        return lines
    read = _read_wheel if name.endswith(WHEEL_SUFFIX) else _read_sdist
    members, lines = _read_both(name, (first, second), read)
    if lines:
        return lines
    lines = _compare_members(name, members[0], members[1])
    return lines or [
        f"{name}: the archives differ but no file in them does; the difference is in the "
        "archive itself (member order, the gzip or archive header)"
    ]


def _read_both(
    name: str, paths: tuple[Path, Path], read: Callable[[Path], T]
) -> tuple[list[T], list[str]]:
    results: list[T] = []
    lines: list[str] = []
    for build, path in zip(BUILDS, paths, strict=True):
        try:
            results.append(read(path))
        except READ_ERRORS as error:
            lines.append(f"read: {name} from the {build} can't be read: {error}")
    return results, lines


def _compare_members(name: str, first: Members, second: Members) -> list[str]:
    lines: list[str] = []
    for path in sorted(first.keys() | second.keys()):
        if path not in second or path not in first:
            build = BUILDS[0] if path in first else BUILDS[1]
            lines.append(f"{name}: {path} is only in the {build}")
            continue
        (first_data, first_meta), (second_data, second_meta) = first[path], second[path]
        if first_data != second_data:
            lines.append(f"{name}: {path} has different contents")
        lines += [
            f"{name}: {path} {field} differs: first build {value!r}, second build "
            f"{second_meta[field]!r}"
            for field, value in first_meta.items()
            if value != second_meta[field]
        ]
    return lines


def _fields(member: object, fields: tuple[str, ...]) -> dict[str, object]:
    return {field: getattr(member, field) for field in fields}


def _read_wheel(path: Path) -> Members:
    with zipfile.ZipFile(path) as archive:
        return {
            info.filename: (archive.read(info), _fields(info, ZIP_FIELDS))
            for info in archive.infolist()
        }


def _read_sdist(path: Path) -> Members:
    with tarfile.open(path, "r:gz") as archive:
        return {
            member.name: (_tar_contents(archive, member), _fields(member, TAR_FIELDS))
            for member in archive.getmembers()
        }


def _tar_contents(archive: tarfile.TarFile, member: tarfile.TarInfo) -> bytes:
    stream = archive.extractfile(member) if member.isfile() else None
    return stream.read() if stream else b""
