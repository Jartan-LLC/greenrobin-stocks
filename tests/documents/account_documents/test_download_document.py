"""One document saved (#17): ``<file_name>.pdf`` inside ``dir_path``, or a raise and no file."""

import os
from pathlib import Path

import pytest

from greenrobin_stocks import Client
from tests.conftest import API, HttpMock
from tests.documents.account_documents.support import (
    DOWNLOAD_FAILURES,
    ID_1,
    OFF_HOST_URLS,
    Failure,
    download_url,
    files_under,
    pdf,
    sent,
)
from tests.support import posix_only

pytestmark = pytest.mark.unit

URL = download_url(ID_1)
CONTENT = pdf("statement")


class TextPath:
    """An ``os.PathLike`` whose path is the text it is given."""

    def __init__(self, path: str) -> None:
        self._path = path

    def __fspath__(self) -> str:
        return self._path


class BytesPath:
    """An ``os.PathLike`` whose path is bytes."""

    def __fspath__(self) -> bytes:
        return b"d"


# <name>.pdf inside a directory given with a trailing separator


def test_the_file_is_saved_inside_a_directory_given_with_a_separator(
    client: Client, http: HttpMock, tmp_path: Path
):
    folder = tmp_path / "d"
    folder.mkdir()
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=f"{folder}{os.sep}")

    assert saved == folder / "statement.pdf"
    assert isinstance(saved, Path)
    assert saved.is_absolute()
    assert saved.read_bytes() == CONTENT
    assert not (folder / "statement .pdf").exists()
    assert files_under(tmp_path) == ["d", "d/statement.pdf"]
    assert sent(http) == [f"GET {URL}"]


# Without a separator, as a string or a path


@pytest.mark.parametrize("form", [str, Path, TextPath], ids=["str", "Path", "PathLike"])
def test_the_file_is_saved_inside_a_directory_given_without_a_separator(
    client: Client, http: HttpMock, tmp_path: Path, form: type
):
    folder = tmp_path / "d"
    folder.mkdir()
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=form(str(folder)))

    assert saved == folder / "statement.pdf"
    assert saved.read_bytes() == CONTENT
    assert files_under(tmp_path) == ["d", "d/statement.pdf"]


# Missing directories are created


def test_missing_nested_directories_are_created(client: Client, http: HttpMock, tmp_path: Path):
    folder = tmp_path / "a" / "b" / "c"
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=folder)

    assert saved == folder / "statement.pdf"
    assert saved.read_bytes() == CONTENT


# robin_documents in the current directory by default


def test_with_no_dir_path_the_file_goes_in_robin_documents(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement")

    assert saved.is_absolute()
    assert saved == Path.cwd() / "robin_documents" / "statement.pdf"
    assert saved.read_bytes() == CONTENT
    assert files_under(tmp_path) == ["robin_documents", "robin_documents/statement.pdf"]


def test_a_relative_dir_path_gives_an_absolute_path(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path="d")

    assert saved == Path.cwd() / "d" / "statement.pdf"


# Named from the URL's segment after documents/


def test_with_no_name_the_file_is_named_from_the_url(
    client: Client, http: HttpMock, tmp_path: Path
):
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, dir_path=tmp_path)

    assert saved == tmp_path / f"{ID_1}.pdf"
    assert saved.read_bytes() == CONTENT


def test_a_url_with_a_query_is_named_from_its_path(client: Client, http: HttpMock, tmp_path: Path):
    url = f"{API}/documents/{ID_1}/download/?token-free=1"
    http.get(url, body=CONTENT)

    saved = client.download_document(url, dir_path=tmp_path)

    assert saved == tmp_path / f"{ID_1}.pdf"


# .pdf is not doubled, and is appended to any other name


@pytest.mark.parametrize(
    ("name", "file_name"),
    [
        ("statement.pdf", "statement.pdf"),
        ("statement.PDF", "statement.PDF"),
        ("statement.Pdf", "statement.Pdf"),
        ("statement.v2", "statement.v2.pdf"),
        ("statement", "statement.pdf"),
    ],
)
def test_the_extension_is_added_once(
    client: Client, http: HttpMock, tmp_path: Path, name: str, file_name: str
):
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name=name, dir_path=tmp_path)

    assert saved == tmp_path / file_name
    assert files_under(tmp_path) == [file_name]


# A file already there is replaced


def test_a_file_already_there_is_replaced(client: Client, http: HttpMock, tmp_path: Path):
    (tmp_path / "statement.pdf").write_bytes(b"older, longer synthetic bytes than the new ones")
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert saved.read_bytes() == CONTENT


# A failed download raises and writes nothing


@pytest.mark.parametrize("failure", DOWNLOAD_FAILURES)
def test_a_failed_download_raises_and_writes_nothing(
    client: Client, http: HttpMock, tmp_path: Path, failure: Failure
):
    reply, expected = failure
    folder = tmp_path / "d"
    http.get(URL, **reply)

    with pytest.raises(expected):
        client.download_document(URL, file_name="statement", dir_path=folder)

    assert not folder.exists()
    assert files_under(tmp_path) == []


# No name and no segment to name the file from


@pytest.mark.parametrize(
    "url",
    [
        f"{API}/documents/",
        f"{API}/documents",
        f"{API}/documents//",
        f"{API}/statements/{ID_1}/",
        API,
    ],
    ids=["trailing-slash", "no-slash", "empty-segment", "no-documents-segment", "no-path"],
)
def test_a_url_with_nothing_to_name_the_file_from_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, url: str
):
    with pytest.raises(ValueError, match=r"^url has no path segment after 'documents/'") as raised:
        client.download_document(url, dir_path=tmp_path)

    assert url not in str(raised.value)
    assert http.calls == []
    assert files_under(tmp_path) == []


def test_such_a_url_with_a_name_is_saved(client: Client, http: HttpMock, tmp_path: Path):
    url = f"{API}/statements/{ID_1}/"
    http.get(url, body=CONTENT)

    saved = client.download_document(url, file_name="statement", dir_path=tmp_path)

    assert saved == tmp_path / "statement.pdf"


# The file never lands outside dir_path


@pytest.mark.parametrize(
    "name",
    # {root} is the test's tmp_path, which holds dir_path.
    ["../out", "2026/../../out", "{root}/out"],
    ids=["parent", "climbs-back-out", "absolute"],
)
def test_a_name_leaving_dir_path_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, name: str
):
    http.get(URL, body=CONTENT)
    target = tmp_path / "target"
    (target / "2026").mkdir(parents=True)

    with pytest.raises(ValueError, match=r"^file_name must name a file inside the directory"):
        client.download_document(URL, file_name=name.format(root=tmp_path), dir_path=target)

    assert http.calls == []
    assert files_under(tmp_path) == ["target", "target/2026"]


@pytest.mark.parametrize("name", ["2026/", "/"], ids=["folder", "separator-only"])
def test_a_name_ending_in_a_separator_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, name: str
):
    http.get(URL, body=CONTENT)

    with pytest.raises(ValueError, match=r"^file_name must end in a file name, not a separator$"):
        client.download_document(URL, file_name=name, dir_path=tmp_path / "d")

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize(
    "name", [".pdf", ".PDF", "2026/.pdf"], ids=["suffix-only", "upper-case", "folder"]
)
def test_a_name_that_is_only_the_suffix_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, name: str
):
    http.get(URL, body=CONTENT)

    with pytest.raises(ValueError, match=r"^file_name must end in a file name, not just '\.pdf'$"):
        client.download_document(URL, file_name=name, dir_path=tmp_path / "d")

    assert http.calls == []
    assert files_under(tmp_path) == []


def test_a_url_segment_that_is_only_the_suffix_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path
):
    url = f"{API}/documents/.pdf/download/"
    http.get(url, body=CONTENT)

    with pytest.raises(
        ValueError, match=r"^the name taken from url must end in a file name, not just '\.pdf'$"
    ):
        client.download_document(url, dir_path=tmp_path / "d")

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("off_host", OFF_HOST_URLS)
def test_a_url_off_robinhoods_hosts_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, off_host: str
):
    url = off_host.format(id=ID_1)

    with pytest.raises(
        ValueError,
        match=r"^url must be an https URL on robinhood\.com or a subdomain; the value isn't shown$",
    ):
        client.download_document(url, file_name="statement", dir_path=tmp_path / "d")

    assert http.calls == []
    assert files_under(tmp_path) == []


def test_a_name_with_folders_lands_in_them_under_dir_path(
    client: Client, http: HttpMock, tmp_path: Path
):
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="2026/statement", dir_path=tmp_path)

    assert saved == tmp_path / "2026" / "statement.pdf"


# tests/documents/test_document_paths.py proves the check refuses this name on Windows.
@posix_only("Windows reads a backslash as a separator")
def test_a_backslash_in_the_url_names_one_file_inside_dir_path(
    client: Client, http: HttpMock, tmp_path: Path
):
    url = f"{API}/documents/..\\..\\out/download/"
    http.get(url, body=CONTENT)

    saved = client.download_document(url, dir_path=tmp_path)

    assert saved == tmp_path / "..\\..\\out.pdf"
    assert files_under(tmp_path) == ["..\\..\\out.pdf"]


# The inputs are checked before any request


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        pytest.param({"url": 5}, TypeError, r"^url must be a str, not int$", id="url-int"),
        pytest.param({"url": None}, TypeError, r"^url must be a str, not NoneType$", id="url-none"),
        pytest.param({"url": ""}, ValueError, r"^url must not be empty$", id="url-empty"),
        pytest.param(
            {"file_name": 5},
            TypeError,
            r"^file_name must be a str or None, not int$",
            id="file_name-int",
        ),
        pytest.param(
            {"file_name": ""}, ValueError, r"^file_name must not be empty$", id="file_name-empty"
        ),
        pytest.param(
            {"dir_path": 5},
            TypeError,
            r"^dir_path must be a str or an os\.PathLike of str, not int$",
            id="dir_path-int",
        ),
        pytest.param(
            {"dir_path": b"d"},
            TypeError,
            r"^dir_path must be a str or an os\.PathLike of str, not bytes$",
            id="dir_path-bytes",
        ),
        pytest.param(
            {"dir_path": BytesPath()},
            TypeError,
            r"^dir_path must be a str or an os\.PathLike of str, not BytesPath$",
            id="dir_path-bytes-path",
        ),
        pytest.param(
            {"dir_path": ""}, ValueError, r"^dir_path must not be empty$", id="dir_path-empty"
        ),
        pytest.param(
            {"dir_path": TextPath("")},
            ValueError,
            r"^dir_path must not be empty$",
            id="dir_path-empty-path",
        ),
        pytest.param(
            {"url": 5, "file_name": 5}, TypeError, r"^url must be a str", id="url-before-file_name"
        ),
        pytest.param(
            {"file_name": "", "dir_path": 5},
            ValueError,
            r"^file_name must not be empty$",
            id="file_name-first",
        ),
        pytest.param(
            {"url": f"{API}/documents/", "dir_path": 5},
            TypeError,
            r"^dir_path must be",
            id="dir_path-before-url-file_name",
        ),
    ],
)
def test_a_bad_input_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, object],
    error: type[Exception],
    message: str,
):
    monkeypatch.chdir(tmp_path)
    call: dict[str, object] = {"url": URL, "file_name": None, "dir_path": None, **arguments}
    url = call.pop("url")

    with pytest.raises(error, match=message):
        client.download_document(url, **call)  # pyright: ignore[reportArgumentType]

    assert http.calls == []
    assert files_under(tmp_path) == []
