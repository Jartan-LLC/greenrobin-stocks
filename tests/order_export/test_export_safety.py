"""An export refuses a name or a target it can't write before its first request.

A NUL character in ``dir_path`` or ``file_name``, or a ``file_name`` whose last part is empty,
``.`` or ``..``, raises ``ValueError``; a FIFO or a directory at the CSV's path raises an
``OSError``. No reply is registered, so a request sent before the refusal would fail the case.
"""

import os
import stat
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.documents.fifos import fifos
from tests.order_export.support import files_under

pytestmark = pytest.mark.unit

EXPORTS = [
    pytest.param("export_completed_stock_orders", id="stock"),
    pytest.param("export_completed_option_orders", id="option"),
    pytest.param("export_completed_crypto_orders", id="crypto"),
]


class TextPath:
    """An ``os.PathLike`` whose path is the text it is given."""

    def __init__(self, path: str) -> None:
        self._path = path

    def __fspath__(self) -> str:
        return self._path


def export(client: Client, method: str, dir_path: Any, **options: Any) -> Any:
    return getattr(client, method)(dir_path, **options)


# A NUL character in a name raises before any request, naming the parameter, not the value


@pytest.mark.parametrize("method", EXPORTS)
@pytest.mark.parametrize("form", [str, TextPath], ids=["str", "PathLike"])
def test_a_nul_in_file_name_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, method: str, form: type
):
    with pytest.raises(ValueError, match=r"^file_name must not hold a NUL character$") as raised:
        export(client, method, tmp_path, file_name=form("x\0y"))

    assert "\0" not in str(raised.value)
    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("method", EXPORTS)
@pytest.mark.parametrize("form", [str, Path], ids=["str", "Path"])
def test_a_nul_in_dir_path_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, method: str, form: type
):
    with pytest.raises(ValueError, match=r"^dir_path must not hold a NUL character$") as raised:
        export(client, method, form(f"{tmp_path}{os.sep}a\0b"), file_name="out")

    assert "\0" not in str(raised.value)
    assert http.calls == []
    assert files_under(tmp_path) == []


# A file_name ending in no file name raises the library's message before any request


@pytest.mark.parametrize("method", EXPORTS)
@pytest.mark.parametrize(
    "name",
    [
        pytest.param(".", id="dot"),
        pytest.param("..", id="dot-dot"),
        pytest.param("a/..", id="folder-dot-dot"),
        pytest.param("x/.", id="folder-dot"),
        pytest.param("./x/.", id="dot-folder-dot"),
        pytest.param(TextPath(""), id="empty-path"),
    ],
)
def test_a_file_name_ending_in_no_file_name_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, method: str, name: str | os.PathLike[str]
):
    with pytest.raises(ValueError, match=r"^file_name must end in a file name"):
        export(client, method, tmp_path, file_name=name)

    assert http.calls == []
    assert files_under(tmp_path) == []


# A target that isn't a regular file raises before any request


@fifos
@pytest.mark.parametrize("method", EXPORTS)
def test_a_fifo_at_the_csv_path_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, method: str
):
    target = tmp_path / "out.csv"
    os.mkfifo(target)

    with pytest.raises(OSError, match=r"^the file to replace isn't a regular file") as raised:
        export(client, method, tmp_path, file_name="out")

    assert str(tmp_path) not in str(raised.value)
    assert http.calls == []
    assert stat.S_ISFIFO(target.stat().st_mode)
    assert files_under(tmp_path) == ["out.csv"]


@pytest.mark.parametrize("method", EXPORTS)
def test_a_directory_at_the_csv_path_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, method: str
):
    target = tmp_path / "out.csv"
    target.mkdir()

    with pytest.raises(IsADirectoryError) as raised:
        export(client, method, tmp_path, file_name="out")

    assert raised.value.filename == str(target)
    assert http.calls == []
    assert target.is_dir()
    assert files_under(tmp_path) == ["out.csv"]
