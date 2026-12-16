"""The downloads name their directory ``dir_path`` and their file ``file_name``, as the exports do.

The 3.4.16 names ``dirpath`` and ``name`` are gone, with no alias: passing one raises
``TypeError`` before anything is sent.
"""

import inspect
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.conftest import API, HttpMock
from tests.documents.account_documents.support import (
    ID_1,
    document,
    download_url,
    files_under,
    pdf,
    register_pages,
)

pytestmark = pytest.mark.unit

URL = download_url(ID_1)
CONTENT = pdf("statement")
KEYWORD = inspect.Parameter.KEYWORD_ONLY
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD


# Each signature: (name, kind, default) after self, in order


@pytest.mark.parametrize("client_class", [Client, AsyncClient])
@pytest.mark.parametrize(
    ("method", "parameters"),
    [
        pytest.param(
            "download_document",
            [
                ("url", POSITIONAL, inspect.Parameter.empty),
                ("file_name", KEYWORD, None),
                ("dir_path", KEYWORD, None),
            ],
            id="download_document",
        ),
        pytest.param(
            "download_all_documents",
            [
                ("doctype", KEYWORD, None),
                ("dir_path", KEYWORD, None),
                ("account_number", KEYWORD, None),
            ],
            id="download_all_documents",
        ),
    ],
)
def test_the_download_takes_dir_path_and_file_name(
    client_class: type[object], method: str, parameters: list[tuple[str, Any, object]]
):
    signature = inspect.signature(getattr(client_class, method))

    found = [
        (parameter.name, parameter.kind, parameter.default)
        for parameter in signature.parameters.values()
    ]

    assert found == [("self", POSITIONAL, inspect.Parameter.empty), *parameters]


# The new names save where asked


def test_download_document_saves_file_name_in_dir_path(
    client: Client, http: HttpMock, tmp_path: Path
):
    http.get(URL, body=CONTENT)

    saved = client.download_document(URL, file_name="statement", dir_path=tmp_path)

    assert saved == tmp_path / "statement.pdf"
    assert saved.read_bytes() == CONTENT


def test_download_all_documents_saves_in_dir_path(client: Client, http: HttpMock, tmp_path: Path):
    folder = tmp_path / "d"
    register_pages(
        http, [document(ID_1, type="account_statement", created_at="2026-01-02T03:04:05Z")]
    )
    http.get(URL, body=CONTENT)

    saved = client.download_all_documents(dir_path=folder)

    assert saved == [folder / f"2026-01-02-account_statement-{ID_1}.pdf"]
    assert saved[0].read_bytes() == CONTENT


# The old names raise TypeError, with nothing sent or written

# Each call: the method, its positional arguments and its keyword arguments.
Call = tuple[str, tuple[object, ...], dict[str, object]]

OLD_KEYWORDS: list[Any] = [
    pytest.param(("download_document", (URL,), {"name": "statement"}), id="document-name"),
    pytest.param(("download_document", (URL,), {"dirpath": "d"}), id="document-dirpath"),
    pytest.param(("download_all_documents", (), {"dirpath": "d"}), id="all-dirpath"),
]


def run(client: Client, call: Call) -> object:
    """Call ``client``'s method as ``call`` describes it."""
    method, arguments, keywords = call
    return getattr(client, method)(*arguments, **keywords)


@pytest.mark.parametrize("call", OLD_KEYWORDS)
def test_an_old_keyword_raises_type_error_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: Call
):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(TypeError, match="unexpected keyword argument"):
        run(client, call)

    assert http.calls == []
    assert files_under(tmp_path) == []


# The refusals name the new parameters

REFUSALS: list[Any] = [
    pytest.param(
        ("download_document", (URL,), {"file_name": ""}),
        ValueError,
        r"^file_name must not be empty$",
        id="document-file_name-empty",
    ),
    pytest.param(
        ("download_document", (URL,), {"file_name": 5}),
        TypeError,
        r"^file_name must be a str or None, not int$",
        id="document-file_name-int",
    ),
    pytest.param(
        ("download_document", (URL,), {"dir_path": ""}),
        ValueError,
        r"^dir_path must not be empty$",
        id="document-dir_path-empty",
    ),
    pytest.param(
        ("download_document", (URL,), {"dir_path": 5}),
        TypeError,
        r"^dir_path must be a str or an os\.PathLike of str, not int$",
        id="document-dir_path-int",
    ),
    pytest.param(
        ("download_all_documents", (), {"dir_path": ""}),
        ValueError,
        r"^dir_path must not be empty$",
        id="all-dir_path-empty",
    ),
    pytest.param(
        ("download_all_documents", (), {"dir_path": 5}),
        TypeError,
        r"^dir_path must be a str or an os\.PathLike of str, not int$",
        id="all-dir_path-int",
    ),
    pytest.param(
        ("download_document", (f"{API}/documents/",), {"file_name": None}),
        ValueError,
        r"^url has no path segment after 'documents/' to name the file from; pass file_name=$",
        id="document-no-segment",
    ),
]


@pytest.mark.parametrize(("call", "error", "message"), REFUSALS)
def test_a_refusal_names_the_new_parameter(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    call: Call,
    error: type[Exception],
    message: str,
):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(error, match=message):
        run(client, call)

    assert http.calls == []
    assert files_under(tmp_path) == []
