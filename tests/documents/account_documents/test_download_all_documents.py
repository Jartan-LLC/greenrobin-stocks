"""The documents saved: the accounts', or one type, or a raise before or between."""

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.documents.account_documents.support import (
    ACCOUNT_A,
    ACCOUNT_B,
    DOCUMENTS_URL,
    DOWNLOAD_FAILURES,
    ID_1,
    ID_2,
    ID_3,
    ID_4,
    LISTING,
    OFF_HOST_URLS,
    Failure,
    answer_listing,
    document,
    download_url,
    files_under,
    pdf,
    register_pages,
    sent,
)
from tests.support import ANSWER_CLAUSE, LETTERED_QR9, REMOVED

pytestmark = pytest.mark.unit

STATEMENT = "account_statement"
CONFIRM = "trade_confirm"


def three_documents() -> list[dict[str, Any]]:
    """Three documents of two types; the third's timestamp is late in its own day."""
    return [
        document(ID_1, type=STATEMENT, created_at="2026-01-02T03:04:05.000000-05:00"),
        document(ID_2, type=CONFIRM, created_at="2026-02-03T04:05:06.000000-05:00"),
        document(ID_3, type=STATEMENT, created_at="2026-03-04T23:30:00.000000-05:00"),
    ]


NAMES = [
    f"2026-01-02-{STATEMENT}-{ID_1}.pdf",
    f"2026-02-03-{CONFIRM}-{ID_2}.pdf",
    f"2026-03-04-{STATEMENT}-{ID_3}.pdf",
]


def register_downloads(http: HttpMock, *ids: str) -> None:
    for document_id in ids:
        http.get(download_url(document_id), body=pdf(document_id))


# Each saved as <date>-<type>-<id>.pdf, with its own bytes, paths in list order


def test_every_document_is_saved_under_its_dated_name(
    client: Client, http: HttpMock, tmp_path: Path
):
    folder = tmp_path / "d"
    register_pages(http, three_documents())
    register_downloads(http, ID_1, ID_2, ID_3)

    saved = client.download_all_documents(dir_path=folder)

    assert saved == [folder / name for name in NAMES]
    assert all(isinstance(path, Path) and path.is_absolute() for path in saved)
    assert [path.read_bytes() for path in saved] == [pdf(ID_1), pdf(ID_2), pdf(ID_3)]
    assert files_under(tmp_path) == ["d", *(f"d/{name}" for name in sorted(NAMES))]
    assert sent(http) == [
        LISTING,
        f"GET {DOCUMENTS_URL}",
        f"GET {download_url(ID_1)}",
        f"GET {download_url(ID_2)}",
        f"GET {download_url(ID_3)}",
    ]


# The same directory rules as one document


def with_separator(path: Path) -> str:
    return f"{path}{os.sep}"


@pytest.mark.parametrize(
    "form", [with_separator, str, Path], ids=["str-with-separator", "str", "Path"]
)
def test_the_files_go_inside_the_directory_however_it_is_given(
    client: Client, http: HttpMock, tmp_path: Path, form: Callable[[Path], str | Path]
):
    folder = tmp_path / "d"
    folder.mkdir()
    register_pages(http, three_documents())
    register_downloads(http, ID_1, ID_2, ID_3)

    saved = client.download_all_documents(dir_path=form(folder))

    assert saved == [folder / name for name in NAMES]
    assert files_under(tmp_path) == ["d", *(f"d/{name}" for name in sorted(NAMES))]


def test_a_missing_nested_directory_is_created(client: Client, http: HttpMock, tmp_path: Path):
    folder = tmp_path / "a" / "b"
    register_pages(http, three_documents()[:1])
    register_downloads(http, ID_1)

    saved = client.download_all_documents(dir_path=folder)

    assert saved == [folder / NAMES[0]]
    assert saved[0].read_bytes() == pdf(ID_1)


def test_with_no_dir_path_the_files_go_in_robin_documents(
    client: Client, http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    register_pages(http, three_documents())
    register_downloads(http, ID_1, ID_2, ID_3)

    saved = client.download_all_documents()

    assert saved == [Path.cwd() / "robin_documents" / name for name in NAMES]
    assert all(path.is_absolute() for path in saved)


# One type


def test_only_the_type_asked_is_saved(client: Client, http: HttpMock, tmp_path: Path):
    documents = [
        document(ID_1, type=CONFIRM),
        document(ID_2, type=STATEMENT),
        document(ID_3, type=CONFIRM),
    ]
    register_pages(http, documents)
    register_downloads(http, ID_2)

    saved = client.download_all_documents(doctype=STATEMENT, dir_path=tmp_path)

    assert saved == [tmp_path / f"2026-01-02-{STATEMENT}-{ID_2}.pdf"]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}", f"GET {download_url(ID_2)}"]


# Nothing to save sends no download and creates nothing


@pytest.mark.parametrize(
    ("documents", "doctype"),
    [
        pytest.param([document(ID_1, type=CONFIRM)], STATEMENT, id="no-match"),
        pytest.param([], None, id="no-documents"),
    ],
)
def test_nothing_to_save_returns_an_empty_list(
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    documents: list[dict[str, Any]],
    doctype: str | None,
):
    folder = tmp_path / "d"
    register_pages(http, documents)

    assert client.download_all_documents(doctype=doctype, dir_path=folder) == []
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert not folder.exists()


# Without account_number, the default account's documents


def test_without_a_number_only_the_default_accounts_documents_are_saved(
    client: Client, http: HttpMock, tmp_path: Path
):
    documents = [
        document(ID_1, account=ACCOUNT_B),
        document(ID_2, account=ACCOUNT_A, type=STATEMENT),
    ]
    register_pages(http, documents, listed=(ACCOUNT_A, ACCOUNT_B))
    register_downloads(http, ID_2)

    saved = client.download_all_documents(dir_path=tmp_path)

    assert [path.name for path in saved] == [f"2026-01-02-{STATEMENT}-{ID_2}.pdf"]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}", f"GET {download_url(ID_2)}"]


# Several accounts' documents, saved in the order of the accounts given


def test_the_accounts_given_are_saved_in_their_order(
    client: Client, http: HttpMock, tmp_path: Path
):
    documents = [
        document(ID_1, account=ACCOUNT_A),
        document(ID_2, account=LETTERED_QR9),
        document(ID_3, account=ACCOUNT_A),
        document(ID_4, account=LETTERED_QR9.lower()),
    ]
    register_pages(http, documents, listed=(ACCOUNT_A, LETTERED_QR9))
    register_downloads(http, ID_1, ID_2, ID_3, ID_4)

    saved = client.download_all_documents(
        dir_path=tmp_path, account_number=[LETTERED_QR9, ACCOUNT_A]
    )

    order = [ID_2, ID_4, ID_1, ID_3]
    assert [path.name for path in saved] == [f"2026-01-02-{CONFIRM}-{i}.pdf" for i in order]
    assert sent(http) == [
        LISTING,
        f"GET {DOCUMENTS_URL}",
        *(f"GET {download_url(i)}" for i in order),
    ]


# One account's documents


def test_only_the_accounts_documents_are_saved(client: Client, http: HttpMock, tmp_path: Path):
    documents = [
        document(ID_1, account=ACCOUNT_B),
        document(ID_2, account=ACCOUNT_A, type=STATEMENT),
        document(ID_3, account=ACCOUNT_A, type=CONFIRM),
    ]
    register_pages(http, documents, listed=(ACCOUNT_A, ACCOUNT_B))
    register_downloads(http, ID_2, ID_3)

    saved = client.download_all_documents(dir_path=tmp_path, account_number=ACCOUNT_A)

    assert [path.name for path in saved] == [
        f"2026-01-02-{STATEMENT}-{ID_2}.pdf",
        f"2026-01-02-{CONFIRM}-{ID_3}.pdf",
    ]
    assert sent(http) == [
        LISTING,
        f"GET {DOCUMENTS_URL}",
        f"GET {download_url(ID_2)}",
        f"GET {download_url(ID_3)}",
    ]


def test_the_account_and_the_type_both_filter(client: Client, http: HttpMock, tmp_path: Path):
    documents = [
        document(ID_1, account=ACCOUNT_B, type=STATEMENT),
        document(ID_2, account=ACCOUNT_A, type=STATEMENT),
        document(ID_3, account=ACCOUNT_A, type=CONFIRM),
    ]
    register_pages(http, documents, listed=(ACCOUNT_A, ACCOUNT_B))
    register_downloads(http, ID_2)

    saved = client.download_all_documents(
        doctype=STATEMENT, dir_path=tmp_path, account_number=ACCOUNT_A
    )

    assert [path.name for path in saved] == [f"2026-01-02-{STATEMENT}-{ID_2}.pdf"]


# Only the documents kept are read into models


@pytest.mark.parametrize(
    ("other", "options"),
    [
        pytest.param({"type": CONFIRM}, {"doctype": STATEMENT}, id="other-type"),
        pytest.param({"account": ACCOUNT_B}, {"account_number": ACCOUNT_A}, id="other-account"),
    ],
)
def test_an_unreadable_document_filtered_out_stops_nothing(
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    other: dict[str, Any],
    options: dict[str, Any],
):
    register_pages(http, [document(ID_1, created_at="x", **other), document(ID_2, type=STATEMENT)])
    register_downloads(http, ID_2)

    saved = client.download_all_documents(dir_path=tmp_path, **options)

    assert [path.name for path in saved] == [f"2026-01-02-{STATEMENT}-{ID_2}.pdf"]


def test_an_unreadable_document_of_the_type_raises_before_any_download(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_pages(
        http, [document(ID_1, type=CONFIRM), document(ID_2, type=STATEMENT, created_at="x")]
    )
    register_downloads(http, ID_1, ID_2)

    with pytest.raises(UnreadableFieldError, match=r"^Document\.created_at: "):
        client.download_all_documents(doctype=STATEMENT, dir_path=tmp_path)

    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]


@pytest.mark.parametrize(
    ("doc_type", "message"),
    [
        pytest.param(
            5, rf"^Document\.type: expected a string; {re.escape(ANSWER_CLAUSE)}$", id="type"
        ),
        pytest.param(
            None,
            rf"^Document: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="not-an-object",
        ),
    ],
)
def test_a_record_whose_type_cant_be_read_raises_before_any_download(
    client: Client, http: HttpMock, tmp_path: Path, doc_type: object, message: str
):
    record: Any = 5 if doc_type is None else document(ID_2, type=doc_type)
    register_pages(http, [document(ID_1, type=STATEMENT), record])
    register_downloads(http, ID_1)

    with pytest.raises(UnreadableFieldError, match=message):
        client.download_all_documents(doctype=STATEMENT, dir_path=tmp_path)

    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]


@pytest.mark.parametrize("number", ["23456789", "12345678"], ids=["suffix", "prefix"])
def test_part_of_an_account_number_saves_nothing(
    client: Client, http: HttpMock, tmp_path: Path, number: str
):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)], listed=(ACCOUNT_A, number))

    assert client.download_all_documents(dir_path=tmp_path, account_number=number) == []
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]


# A failed download raises; files before it stay, later documents aren't asked


@pytest.mark.parametrize("failure", DOWNLOAD_FAILURES)
def test_a_failed_second_download_raises_and_keeps_the_first_file(
    client: Client, http: HttpMock, tmp_path: Path, failure: Failure
):
    reply, expected = failure
    folder = tmp_path / "d"
    register_pages(http, three_documents())
    http.get(download_url(ID_1), body=pdf(ID_1))
    http.get(download_url(ID_2), **reply)
    http.get(download_url(ID_3), body=pdf(ID_3))

    with pytest.raises(expected):
        client.download_all_documents(dir_path=folder)

    assert files_under(tmp_path) == ["d", f"d/{NAMES[0]}"]
    assert (folder / NAMES[0]).read_bytes() == pdf(ID_1)
    requested = sent(http)
    assert requested[:4] == [
        LISTING,
        f"GET {DOCUMENTS_URL}",
        f"GET {download_url(ID_1)}",
        f"GET {download_url(ID_2)}",
    ]
    assert f"GET {download_url(ID_3)}" not in requested


def test_a_failed_second_save_raises_and_keeps_the_first_file(
    client: Client, http: HttpMock, tmp_path: Path
):
    folder = tmp_path / "d"
    (folder / NAMES[1]).mkdir(parents=True)
    register_pages(http, three_documents())
    register_downloads(http, ID_1, ID_2, ID_3)

    # A directory at the second file's path makes its write raise an OSError naming it.
    with pytest.raises(OSError, match=re.escape(NAMES[1])):
        client.download_all_documents(dir_path=folder)

    assert files_under(tmp_path) == ["d", f"d/{NAMES[0]}", f"d/{NAMES[1]}"]
    assert (folder / NAMES[0]).read_bytes() == pdf(ID_1)
    assert f"GET {download_url(ID_3)}" not in sent(http)


# A failed list read sends no download


def test_a_failed_list_read_raises_and_sends_no_download(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, ACCOUNT_A)
    http.get(DOCUMENTS_URL, query={}, status=500, body="synthetic")

    with pytest.raises(RequestRefusedError):
        client.download_all_documents(dir_path=tmp_path / "d")

    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


# A document missing a field its file needs raises before any download


FIELDS = ["type", "created_at", "download_url"]
ABSENT = [pytest.param(REMOVED, id="removed"), pytest.param(None, id="null")]


@pytest.mark.parametrize("absent", ABSENT)
@pytest.mark.parametrize("field", FIELDS)
def test_a_missing_field_is_named_with_the_documents_id(
    client: Client, http: HttpMock, tmp_path: Path, field: str, absent: object
):
    documents = three_documents()
    overrides: dict[str, Any] = {field: absent}
    documents[1] = document(ID_2, **overrides)
    register_pages(http, documents)

    with pytest.raises(
        IncompleteResponseError,
        match=rf"^Robinhood's answer for '{ID_2}' has no {field}; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.download_all_documents(dir_path=tmp_path / "d")

    assert (raised.value.field, raised.value.subject) == (field, ID_2)
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("absent", [*ABSENT, pytest.param("", id="empty")])
def test_a_missing_id_is_named_with_the_documents_position(
    client: Client, http: HttpMock, tmp_path: Path, absent: object
):
    documents = three_documents()
    documents[2] = document(ID_3, id=absent, download_url=REMOVED)
    register_pages(http, documents)

    with pytest.raises(
        IncompleteResponseError,
        match=rf"^Robinhood's answer for 'documents\[2\]' has no id; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.download_all_documents(dir_path=tmp_path / "d")

    assert (raised.value.field, raised.value.subject) == ("id", "documents[2]")
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


def test_the_position_is_in_robinhoods_list(client: Client, http: HttpMock, tmp_path: Path):
    documents = [
        document(ID_1, account=ACCOUNT_B),
        document(ID_2, account=ACCOUNT_A),
        document(ID_3, account=ACCOUNT_A, id=None),
    ]
    register_pages(http, documents)

    with pytest.raises(
        IncompleteResponseError,
        match=rf"for 'documents\[2\]' has no id; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.download_all_documents(dir_path=tmp_path, account_number=ACCOUNT_A)


def test_the_fields_are_checked_in_order(client: Client, http: HttpMock, tmp_path: Path):
    register_pages(http, [document(ID_1, type=None, created_at=None, download_url=None)])

    with pytest.raises(
        IncompleteResponseError, match=rf"for '{ID_1}' has no type; {re.escape(ANSWER_CLAUSE)}$"
    ):
        client.download_all_documents(dir_path=tmp_path)


def test_a_document_of_another_type_is_not_checked(client: Client, http: HttpMock, tmp_path: Path):
    documents = [document(ID_1, type=CONFIRM, download_url=None), document(ID_2, type=STATEMENT)]
    register_pages(http, documents)
    register_downloads(http, ID_2)

    saved = client.download_all_documents(doctype=STATEMENT, dir_path=tmp_path)

    assert [path.name for path in saved] == [f"2026-01-02-{STATEMENT}-{ID_2}.pdf"]


# A download_url off Robinhood's hosts raises before any download, so no token reaches it


@pytest.mark.parametrize("off_host", OFF_HOST_URLS)
def test_a_download_url_off_robinhoods_hosts_raises_before_any_download(
    client: Client, http: HttpMock, tmp_path: Path, off_host: str
):
    documents = three_documents()
    documents[1] = document(ID_2, download_url=off_host.format(id=ID_2))
    register_pages(http, documents)
    register_downloads(http, ID_1, ID_3)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {DOCUMENTS_URL}: a document's download_url isn't "
            rf"an https URL on robinhood\.com or a subdomain; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.download_all_documents(dir_path=tmp_path / "d")

    assert raised.value.status is None
    assert raised.value.body == documents[1]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


# An account that isn't empty and isn't an account URL raises before any download


def test_an_account_that_isnt_an_account_url_raises_before_any_download(
    client: Client, http: HttpMock, tmp_path: Path
):
    documents = three_documents()
    documents[1]["account"] = "https://[::1/accounts/123456789/"
    register_pages(http, documents)
    register_downloads(http, ID_1, ID_3)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {DOCUMENTS_URL}: a document's account isn't an account "
            rf"URL; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.download_all_documents(dir_path=tmp_path / "d")

    assert raised.value.status is None
    assert raised.value.body == documents[1]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


# A type that isn't one part of letters, digits, _ and - raises before any download


UNSAFE_TYPES = [
    pytest.param("tax/1099", id="slash"),
    pytest.param("tax\\1099", id="backslash"),
    pytest.param("a:b", id="colon"),
    pytest.param("..", id="dots"),
    pytest.param("a..b", id="inner-dots"),
    pytest.param("a b", id="space"),
    pytest.param("x/../../escape", id="climbs-out"),
    pytest.param("/../escape", id="rooted-climb"),
    pytest.param("x/../y", id="dots-part"),
    pytest.param("stat\u00e9ment", id="non-ascii-letter"),
    pytest.param("statement\n", id="trailing-newline"),
]


@pytest.mark.parametrize("unsafe", UNSAFE_TYPES)
def test_a_type_that_isnt_one_safe_part_raises_before_any_download(
    client: Client, http: HttpMock, tmp_path: Path, unsafe: str
):
    documents = three_documents()
    documents[1] = document(ID_2, type=unsafe)
    register_pages(http, documents)
    register_downloads(http, ID_1, ID_3)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {DOCUMENTS_URL}: a document's type isn't ASCII letters, "
            rf"digits, '_' and '-' only; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.download_all_documents(dir_path=tmp_path / "d")

    assert raised.value.status is None
    assert raised.value.body == documents[1]
    assert unsafe not in str(raised.value)
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


def test_an_empty_type_is_a_missing_type(client: Client, http: HttpMock, tmp_path: Path):
    documents = three_documents()
    documents[1] = document(ID_2, type="")
    register_pages(http, documents)

    with pytest.raises(
        IncompleteResponseError,
        match=rf"^Robinhood's answer for '{ID_2}' has no type; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.download_all_documents(dir_path=tmp_path / "d")

    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
    assert files_under(tmp_path) == []


@pytest.mark.parametrize(
    "doctype", ["account_statement", "1099-B", "A_9-z"], ids=["snake", "dash", "mixed"]
)
def test_a_type_of_letters_digits_underscores_and_dashes_is_saved(
    client: Client, http: HttpMock, tmp_path: Path, doctype: str
):
    folder = tmp_path / "d"
    register_pages(
        http, [document(ID_1, type=doctype, created_at="2026-01-02T03:04:05.000000-05:00")]
    )
    register_downloads(http, ID_1)

    saved = client.download_all_documents(dir_path=folder)

    assert saved == [folder / f"2026-01-02-{doctype}-{ID_1}.pdf"]
    assert saved[0].read_bytes() == pdf(ID_1)


# The inputs are checked before any request


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        pytest.param(
            {"doctype": 5}, TypeError, r"^doctype must be a str or None, not int$", id="doctype"
        ),
        pytest.param(
            {"doctype": ""}, ValueError, r"^doctype must not be empty$", id="doctype-empty"
        ),
        pytest.param(
            {"account_number": 5},
            TypeError,
            r"^account_number must be a string of ASCII letters and digits, or a sequence "
            r"of them, not int$",
            id="account-number",
        ),
        pytest.param(
            {"account_number": {ACCOUNT_A}},
            TypeError,
            r"^account_number must be a string of ASCII letters and digits, or a sequence "
            r"of them, not set$",
            id="account-number-set",
        ),
        pytest.param(
            {"account_number": []},
            ValueError,
            r"^account_number must name at least one account when it is a sequence$",
            id="account-number-empty-list",
        ),
        pytest.param(
            {"account_number": ""},
            ValueError,
            r"^account_number must be one or more ASCII letters and digits; the value isn't shown$",
            id="account-number-empty",
        ),
        pytest.param(
            {"dir_path": 5},
            TypeError,
            r"^dir_path must be a str or an os\.PathLike of str, not int$",
            id="dir_path-int",
        ),
        pytest.param(
            {"dir_path": ""}, ValueError, r"^dir_path must not be empty$", id="dir_path-empty"
        ),
        pytest.param(
            {"doctype": 5, "dir_path": 5}, TypeError, r"^doctype must be", id="doctype-first"
        ),
        pytest.param(
            {"dir_path": "", "account_number": 5},
            ValueError,
            r"^dir_path must not be empty$",
            id="dir_path-before-account-number",
        ),
    ],
)
def test_a_bad_input_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, Any],
    error: type[Exception],
    message: str,
):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(error, match=message):
        client.download_all_documents(**arguments)

    assert http.calls == []
    assert files_under(tmp_path) == []
