"""A download refuses a name it can't save before any request, and replaces only a regular file, whole.

A NUL character in ``file_name`` or ``dir_path``, or a ``file_name`` whose last part is empty,
``.`` or ``..``, raises ``ValueError`` before anything is sent. The save writes through the
export's whole-file replace: a failed replace leaves the old file, a replaced file keeps its mode
and a symlink stays a link. A FIFO at the target raises without blocking and nothing is written.
"""

import errno
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.documents.account_documents.support import (
    ID_1,
    document,
    download_url,
    files_under,
    pdf,
    register_pages,
    sent,
)
from tests.documents.fifos import call_within, fifos
from tests.support import posix_only

pytestmark = pytest.mark.unit

posix_modes = posix_only("POSIX file modes and symlinks")

URL = download_url(ID_1)
CONTENT = pdf("statement")
KEPT = pdf("kept")


@contextmanager
def umask(mask: int) -> Generator[None]:
    previous = os.umask(mask)
    try:
        yield
    finally:
        os.umask(previous)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# A NUL character in a name raises before any request, naming the parameter, not the value

# Each call: the method, its positional arguments and its keyword arguments.
Call = tuple[str, tuple[object, ...], dict[str, object]]

NUL_NAMES: list[Any] = [
    pytest.param(
        ("download_document", (URL,), {"file_name": "x\0y"}), "file_name", id="document-file_name"
    ),
    pytest.param(
        ("download_document", (URL,), {"dir_path": "a\0b"}), "dir_path", id="document-dir_path"
    ),
    pytest.param(
        ("download_document", (URL,), {"dir_path": Path("a\0b")}),
        "dir_path",
        id="document-dir_path-path",
    ),
    pytest.param(
        ("download_all_documents", (), {"dir_path": "a\0b"}), "dir_path", id="all-dir_path"
    ),
]


@pytest.mark.parametrize(("call", "parameter"), NUL_NAMES)
def test_a_nul_in_a_name_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    call: Call,
    parameter: str,
):
    monkeypatch.chdir(tmp_path)
    method, arguments, keywords = call

    with pytest.raises(ValueError, match=rf"^{parameter} must not hold a NUL character$") as raised:
        getattr(client, method)(*arguments, **keywords)

    assert "\0" not in str(raised.value)
    assert http.calls == []
    assert files_under(tmp_path) == []


# A file_name ending in no file name raises the library's message before any request


@pytest.mark.parametrize(
    "name",
    [".", "..", "a/..", "x/.", "./x/."],
    ids=["dot", "dot-dot", "folder-dot-dot", "folder-dot", "dot-folder-dot"],
)
def test_a_file_name_ending_in_no_file_name_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, name: str
):
    with pytest.raises(ValueError, match=r"^file_name must end in a file name"):
        client.download_document(URL, file_name=name, dir_path=tmp_path)

    assert http.calls == []
    assert files_under(tmp_path) == []


# The save replaces the file whole: a failed replace leaves the old bytes


def test_a_failed_replace_leaves_the_old_file(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "statement.pdf"
    target.write_bytes(KEPT)
    http.get(URL, body=CONTENT)
    failure = OSError(errno.EXDEV, "synthetic rename failure")

    def refuse(*_: object, **__: object) -> None:
        raise failure

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError, match="synthetic rename failure") as raised:
        client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert raised.value is failure
    assert target.read_bytes() == KEPT
    assert files_under(tmp_path) == ["statement.pdf"]


@posix_modes
@pytest.mark.parametrize("kept", [0o600, 0o666], ids=["0600", "0666"])
def test_a_replaced_file_is_a_new_file_with_the_old_mode(
    client: Client, http: HttpMock, tmp_path: Path, kept: int
):
    target = tmp_path / "statement.pdf"
    target.write_bytes(KEPT)
    target.chmod(kept)
    old = target.stat().st_ino
    http.get(URL, body=CONTENT)

    with umask(0o022):
        saved = client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert saved == target
    assert target.read_bytes() == CONTENT
    assert target.stat().st_ino != old
    assert mode(target) == kept
    assert files_under(tmp_path) == ["statement.pdf"]


@posix_modes
def test_a_symlinked_target_stays_a_link_to_the_new_content(
    client: Client, http: HttpMock, tmp_path: Path
):
    real = tmp_path / "real.pdf"
    real.write_bytes(KEPT)
    real.chmod(0o640)
    old = real.stat().st_ino
    link = tmp_path / "statement.pdf"
    link.symlink_to(real)
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert saved == link
    assert link.is_symlink()
    assert link.readlink() == real
    assert real.read_bytes() == CONTENT
    assert real.stat().st_ino != old
    assert mode(real) == 0o640
    assert files_under(tmp_path) == ["real.pdf", "statement.pdf"]


def test_download_all_documents_replaces_a_file_whole(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    register_pages(
        http, [document(ID_1, type="account_statement", created_at="2026-01-02T03:04:05Z")]
    )
    http.get(URL, body=CONTENT)
    target = tmp_path / f"2026-01-02-account_statement-{ID_1}.pdf"
    target.write_bytes(KEPT)
    failure = OSError(errno.EXDEV, "synthetic rename failure")

    def refuse(*_: object, **__: object) -> None:
        raise failure

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError, match="synthetic rename failure"):
        client.download_all_documents(dir_path=tmp_path)

    assert target.read_bytes() == KEPT
    assert files_under(tmp_path) == [target.name]


# A target that isn't a regular file is refused, with nothing written


@fifos
def test_a_fifo_at_the_target_raises_without_blocking_or_writing(
    client: Client, http: HttpMock, tmp_path: Path
):
    target = tmp_path / "statement.pdf"
    os.mkfifo(target)
    http.get(URL, body=CONTENT)

    with pytest.raises(OSError, match=r"^the file to replace isn't a regular file") as raised:
        call_within(
            target,
            lambda: client.download_document(URL, file_name="statement", dir_path=tmp_path),
        )

    assert str(tmp_path) not in str(raised.value)
    assert stat.S_ISFIFO(target.stat().st_mode)
    assert files_under(tmp_path) == ["statement.pdf"]
    assert sent(http) == [f"GET {URL}"]


def test_a_directory_at_the_target_raises_is_a_directory(
    client: Client, http: HttpMock, tmp_path: Path
):
    target = tmp_path / "statement.pdf"
    target.mkdir()
    http.get(URL, body=CONTENT)

    with pytest.raises(IsADirectoryError):
        client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert target.is_dir()
    assert files_under(tmp_path) == ["statement.pdf"]
