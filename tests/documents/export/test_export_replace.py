"""A CSV export replaces its file whole: a failure leaves the previous file, and its mode stays.

Each case runs the stock export, on both clients, over an empty history, so the new file holds
the header only. The mode, symlink and unwritable cases are POSIX only, and set the umask
themselves; the failure cases run on every platform.
"""

import errno
import os
import pathlib
import stat
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any, Self

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.documents.export.support import (
    ORDERS_URL,
    STOCK_HEADER,
    answer_listing,
    files_under,
    page,
    read_csv,
)
from tests.support import posix_only

pytestmark = pytest.mark.unit

posix_modes = posix_only("POSIX file modes")

KEPT = b"kept,as,it,was\r\n"


@pytest.fixture(autouse=True)
def empty_history(http: HttpMock) -> None:
    """Answer the account listing, and the default account's history with one empty page."""
    answer_listing(http)
    http.get(ORDERS_URL, json=page([]))


def export(client: Client, folder: Path) -> Path:
    return client.export_completed_stock_orders(folder, file_name="stocks")


@contextmanager
def umask(mask: int) -> Generator[None]:
    previous = os.umask(mask)
    try:
        yield
    finally:
        os.umask(previous)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class _WrappedFile:
    """The temporary file's writer, as ``os.fdopen`` returns it, whose ``write`` a case changes."""

    def __init__(self, file: IO[Any]) -> None:
        self._file = file

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()

    def write(self, data: bytes) -> int:
        return self._file.write(data)

    def flush(self) -> None:
        self._file.flush()

    def fileno(self) -> int:
        return self._file.fileno()


class _FailingFile(_WrappedFile):
    """Writes the first half of the data, then raises ``failure``."""

    def __init__(self, file: IO[Any], failure: BaseException) -> None:
        super().__init__(file)
        self._failure = failure

    def write(self, data: bytes) -> int:
        self._file.write(data[: len(data) // 2])
        self._file.flush()
        raise self._failure


def fail_the_write(monkeypatch: pytest.MonkeyPatch, failure: BaseException) -> None:
    """Make every file ``os.fdopen`` opens for writing fail part-way through its write."""
    fdopen = os.fdopen

    def failing(fd: int, mode: str) -> _FailingFile:
        return _FailingFile(fdopen(fd, mode), failure)

    monkeypatch.setattr(os, "fdopen", failing)


# A target that doesn't exist yet gets the default mode


@posix_modes
def test_a_new_csv_gets_the_default_mode(client: Client, tmp_path: Path):
    with umask(0o027):
        path = export(client, tmp_path)

    assert mode(path) == 0o640
    assert read_csv(path) == [STOCK_HEADER]
    assert files_under(tmp_path) == ["stocks.csv"]


# A failure while writing, or an interrupt, leaves the previous file whole or none


FAILURES = [
    pytest.param(OSError(errno.ENOSPC, "No space left on device"), id="ENOSPC"),
    pytest.param(KeyboardInterrupt(), id="KeyboardInterrupt"),
]


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_failed_write_leaves_the_previous_file_or_none(
    client: Client,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
    existing: bool,
):
    target = tmp_path / "stocks.csv"
    if existing:
        target.write_bytes(KEPT)
    fail_the_write(monkeypatch, failure)

    with pytest.raises(type(failure)) as raised:
        export(client, tmp_path)

    assert raised.value is failure
    if existing:
        assert target.read_bytes() == KEPT
        assert files_under(tmp_path) == ["stocks.csv"]
    else:
        assert files_under(tmp_path) == []


# A failure during the rename itself leaves the previous file and its mode


def test_a_failed_rename_leaves_the_previous_file(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "stocks.csv"
    target.write_bytes(KEPT)
    if os.name == "posix":
        target.chmod(0o640)
    failure = OSError(errno.EXDEV, "synthetic rename failure")

    def refuse(*_: object, **__: object) -> None:
        raise failure

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError, match="synthetic rename failure") as raised:
        export(client, tmp_path)

    assert raised.value is failure
    assert target.read_bytes() == KEPT
    if os.name == "posix":
        assert mode(target) == 0o640
    assert files_under(tmp_path) == ["stocks.csv"]


# An existing target keeps its mode exactly, with no umask applied


@posix_modes
@pytest.mark.parametrize("kept", [0o640, 0o666], ids=["0640", "0666"])
def test_an_existing_csv_keeps_its_mode(client: Client, tmp_path: Path, kept: int):
    target = tmp_path / "stocks.csv"
    target.write_bytes(KEPT)
    target.chmod(kept)

    with umask(0o022):
        path = export(client, tmp_path)

    assert path == target
    assert mode(target) == kept
    assert read_csv(target) == [STOCK_HEADER]
    assert files_under(tmp_path) == ["stocks.csv"]


# The temporary file is never wider than the final mode while it holds content


def record_temporary_modes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the temporary file's mode at each write to it and at its ``fsync``."""
    seen: list[int] = []
    fdopen, fsync = os.fdopen, os.fsync

    class Recorded(_WrappedFile):
        def write(self, data: bytes) -> int:
            seen.append(stat.S_IMODE(os.fstat(self.fileno()).st_mode))
            return super().write(data)

    def recorded_fdopen(fd: int, mode: str) -> Recorded:
        return Recorded(fdopen(fd, mode))

    def recorded_fsync(fd: int) -> None:
        status = os.fstat(fd)
        if stat.S_ISREG(status.st_mode):
            seen.append(stat.S_IMODE(status.st_mode))
        fsync(fd)

    monkeypatch.setattr(os, "fdopen", recorded_fdopen)
    monkeypatch.setattr(os, "fsync", recorded_fsync)
    return seen


@posix_modes
def test_a_private_csv_is_never_written_wider_than_its_mode(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "stocks.csv"
    target.write_bytes(KEPT)
    target.chmod(0o600)
    seen = record_temporary_modes(monkeypatch)

    with umask(0o022):
        export(client, tmp_path)

    assert seen
    assert [recorded for recorded in seen if recorded & ~0o600] == []
    assert mode(target) == 0o600


@posix_modes
def test_a_new_csv_is_written_with_its_final_mode(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    seen = record_temporary_modes(monkeypatch)

    with umask(0o022):
        path = export(client, tmp_path)

    assert seen
    assert all(recorded == 0o644 for recorded in seen)
    assert mode(path) == 0o644


# A target the user can't write raises as today, before any temporary file


@posix_modes
@pytest.mark.skipif(
    sys.platform != "win32" and os.geteuid() == 0, reason="root writes a read-only file"
)
def test_a_csv_the_user_cant_write_raises_before_any_temporary_file(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "stocks.csv"
    target.write_bytes(KEPT)
    target.chmod(0o444)
    created: list[str] = []
    open_ = os.open

    def recorded_open(path: str | os.PathLike[str], flags: int, *args: Any, **kwargs: Any) -> int:
        if flags & os.O_CREAT:
            created.append(os.fspath(path))
        return open_(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", recorded_open)

    with pytest.raises(PermissionError) as raised:
        export(client, tmp_path)

    assert raised.value.filename == str(target)
    assert created == []
    assert target.read_bytes() == KEPT
    assert mode(target) == 0o444
    assert files_under(tmp_path) == ["stocks.csv"]


# A symlinked target: the file it names is replaced and the link stays


@posix_modes
def test_a_symlinked_csv_stays_a_link_to_the_new_content(client: Client, tmp_path: Path):
    real = tmp_path / "real.csv"
    real.write_bytes(KEPT)
    real.chmod(0o640)
    link = tmp_path / "stocks.csv"
    link.symlink_to(real)

    path = export(client, tmp_path)

    assert path == link
    assert link.is_symlink()
    assert link.readlink() == real
    assert read_csv(real) == [STOCK_HEADER]
    assert mode(real) == 0o640
    assert files_under(tmp_path) == ["real.csv", "stocks.csv"]


@posix_modes
def test_a_dangling_symlink_gets_the_file_it_names(client: Client, tmp_path: Path):
    real = tmp_path / "real.csv"
    link = tmp_path / "stocks.csv"
    link.symlink_to(real)

    export(client, tmp_path)

    assert link.is_symlink()
    assert read_csv(real) == [STOCK_HEADER]
    assert files_under(tmp_path) == ["real.csv", "stocks.csv"]


@posix_modes
def test_a_symlink_loop_raises_as_today(client: Client, tmp_path: Path):
    link, other = tmp_path / "stocks.csv", tmp_path / "other.csv"
    link.symlink_to(other)
    other.symlink_to(link)

    with pytest.raises(OSError, match="symbolic links") as raised:
        export(client, tmp_path)

    assert raised.value.errno == errno.ELOOP
    assert files_under(tmp_path) == ["other.csv", "stocks.csv"]


# A folder that goes away after the locate raises FileNotFoundError, as today


def test_a_folder_gone_after_the_locate_raises_file_not_found(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    folder = (tmp_path / "out").resolve()
    folder.mkdir()
    is_dir = pathlib.Path.is_dir
    removed: list[Path] = []

    def remove_after_the_check(self: Path) -> bool:
        found = is_dir(self)
        if self == folder and not removed:
            folder.rmdir()
            removed.append(self)
        return found

    monkeypatch.setattr(pathlib.Path, "is_dir", remove_after_the_check)

    with pytest.raises(FileNotFoundError) as raised:
        export(client, folder)

    assert removed == [folder]
    assert raised.value.filename == str(folder / "stocks.csv")
    assert files_under(tmp_path) == []
