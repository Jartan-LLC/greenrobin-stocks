"""The document list: models, every page, one account's documents, failures raising."""

import datetime
import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    Document,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.documents.account_documents.support import (
    ACCOUNT_A,
    ACCOUNT_B,
    ACCOUNT_LETTERS,
    DOCUMENTS_URL,
    ID_1,
    ID_2,
    ID_3,
    ID_4,
    REMOVED,
    document,
    fixture_page,
    page,
    page_link,
    register_pages,
    sent,
)
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

OFFSET = datetime.timezone(datetime.timedelta(hours=-5))


# The committed page reads as one Document


def test_the_committed_page_reads_as_one_document(client: Client, http: HttpMock):
    payload = fixture_page()
    http.get(DOCUMENTS_URL, query={}, json=payload)
    item = payload["results"][0]

    result = client.get_documents()

    assert sent(http) == [f"GET {DOCUMENTS_URL}"]
    assert len(result) == 1
    (only,) = result
    assert isinstance(only, Document)
    assert only.id == "facade05-0000-4000-8000-000000000001"
    assert only.date == datetime.date(2026, 1, 2)
    assert only.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=OFFSET)
    assert only.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=OFFSET)
    assert only.is_from_rhs is True
    assert only.type == "trade_confirm"
    assert only.url == item["url"]
    assert only.account == item["account"]
    assert only.download_url == item["download_url"]
    assert only.filetype == "xxx"
    inserts = [getattr(only, f"insert_{n}_url") for n in range(1, 7)]
    assert inserts == [None] * 6
    assert only.raw == item


# Every page, in page order


def test_every_page_is_read_in_order(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1), document(ID_2)], [document(ID_3)], [document(ID_4)])

    result = client.get_documents()

    assert [d.id for d in result] == [ID_1, ID_2, ID_3, ID_4]
    assert sent(http) == [
        f"GET {DOCUMENTS_URL}",
        f"GET {page_link(2)}",
        f"GET {page_link(3)}",
    ]


# No documents reads []


def test_no_documents_reads_an_empty_list(client: Client, http: HttpMock):
    http.get(DOCUMENTS_URL, query={}, json=page([]))

    assert client.get_documents() == []


# A failed page raises, no partial list


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, id="refused"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
        ),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_failed_second_page_raises(
    client: Client, http: HttpMock, reply: dict[str, object], expected: type[Exception]
):
    http.get(DOCUMENTS_URL, query={}, json=page([document(ID_1)], page_link(2)))
    http.get(DOCUMENTS_URL, query={"cursor": "2"}, **reply)

    with pytest.raises(expected):
        client.get_documents()


def test_an_unreadable_document_raises_naming_the_field(client: Client, http: HttpMock):
    http.get(
        DOCUMENTS_URL, query={}, json=page([document(ID_1), document(ID_2, created_at="yesterday")])
    )

    with pytest.raises(UnreadableFieldError, match=r"^Document\.created_at: "):
        client.get_documents()


# One account's documents, from the same request


def test_one_accounts_documents_are_kept_in_list_order(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B)],
        [document(ID_3, account=ACCOUNT_A), document(ID_4, account=ACCOUNT_B)],
    )

    result = client.get_documents(account_number=ACCOUNT_A)

    assert [d.id for d in result] == [ID_1, ID_3]
    assert sent(http) == [f"GET {DOCUMENTS_URL}", f"GET {page_link(2)}"]


def test_the_other_accounts_documents_are_kept_for_its_number(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B)])

    result = client.get_documents(account_number=ACCOUNT_B)

    assert [d.id for d in result] == [ID_2]


# A number no document names reads []


def test_a_number_no_document_names_reads_an_empty_list(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)])

    assert client.get_documents(account_number=ACCOUNT_B) == []


@pytest.mark.parametrize("number", ["", "1234-5678"], ids=["empty", "not-alphanumeric"])
def test_a_number_naming_no_account_raises_before_any_request(
    client: Client, http: HttpMock, number: str
):
    with pytest.raises(
        ValueError,
        match=r"^account_number must be a non-empty string of ASCII letters and digits only$",
    ):
        client.get_documents(account_number=number)

    assert http.calls == []


# The number is compared exactly


@pytest.mark.parametrize("number", ["23456789", "12345678"], ids=["proper-suffix", "proper-prefix"])
def test_a_part_of_the_number_matches_nothing(client: Client, http: HttpMock, number: str):
    register_pages(http, [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_A)])

    assert client.get_documents(account_number=number) == []


def test_the_letter_case_of_the_number_counts(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_LETTERS)])

    assert client.get_documents(account_number=ACCOUNT_LETTERS.lower()) == []


def test_the_letter_case_of_the_number_matches_as_written(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_LETTERS)])

    assert [d.id for d in client.get_documents(account_number=ACCOUNT_LETTERS)] == [ID_1]


@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["removed", "null", "empty"])
def test_a_document_with_no_account_never_matches(client: Client, http: HttpMock, absent: object):
    item = document(ID_1)
    if absent is REMOVED:
        del item["account"]
    else:
        item["account"] = absent
    register_pages(http, [item])

    assert client.get_documents(account_number=ACCOUNT_A) == []
    assert [d.id for d in client.get_documents()] == [ID_1]


def test_an_account_url_with_no_path_never_matches(client: Client, http: HttpMock):
    item = document(ID_1)
    item["account"] = "https://robinhood"
    register_pages(http, [item])

    assert client.get_documents(account_number="robinhood") == []


def test_an_account_that_isnt_a_url_raises_given_a_number(client: Client, http: HttpMock):
    documents = [document(ID_1), document(ID_2)]
    documents[1]["account"] = "https://[bad/accounts/123456789/"
    register_pages(http, documents)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^Unexpected answer: GET {DOCUMENTS_URL}: a document's account isn't a URL "
            r"that can be read$"
        ),
    ) as raised:
        client.get_documents(account_number=ACCOUNT_A)

    assert raised.value.status is None
    assert raised.value.body == documents[1]
    assert [d.id for d in client.get_documents()] == [ID_1, ID_2]


# Given a number, only that account's documents are read into models


def test_another_accounts_unreadable_document_stops_nothing(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B, created_at="x")],
    )

    assert [d.id for d in client.get_documents(account_number=ACCOUNT_A)] == [ID_1]


def test_the_accounts_unreadable_document_raises(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_B), document(ID_2, account=ACCOUNT_A, created_at="x")],
    )

    with pytest.raises(UnreadableFieldError, match=r"^Document\.created_at: "):
        client.get_documents(account_number=ACCOUNT_A)


@pytest.mark.parametrize(
    ("account", "message"),
    [
        pytest.param(5, r"^Document\.account: expected a string$", id="account"),
        pytest.param(None, r"^Document: expected a JSON object$", id="not-an-object"),
    ],
)
def test_a_record_whose_account_cant_be_read_raises(
    client: Client, http: HttpMock, account: object, message: str
):
    record: Any = 5 if account is None else {**document(ID_2), "account": account}
    register_pages(http, [document(ID_1, account=ACCOUNT_A), record])

    with pytest.raises(UnreadableFieldError, match=message):
        client.get_documents(account_number=ACCOUNT_A)


@pytest.mark.parametrize("number", [123456789, b"123456789"], ids=["int", "bytes"])
def test_a_number_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, number: object
):
    with pytest.raises(
        TypeError, match=rf"^account_number must be a str or None, not {type(number).__name__}$"
    ):
        client.get_documents(account_number=number)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# The account number appears in no record and no message


def test_a_filtered_read_leaks_no_account_number(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)], [document(ID_2, account=ACCOUNT_B)])

    with leak_check(ACCOUNT_A) as check:
        result = client.get_documents(account_number=ACCOUNT_A)

    assert [d.id for d in result] == [ID_1]
    assert check.records


def test_a_refused_filtered_read_leaks_no_account_number(client: Client, http: HttpMock):
    http.get(DOCUMENTS_URL, query={}, json=page([document(ID_1)], page_link(2)))
    http.get(DOCUMENTS_URL, query={"cursor": "2"}, status=500, body="synthetic")

    with leak_check(ACCOUNT_A) as check:
        with pytest.raises(RequestRefusedError) as excinfo:
            client.get_documents(account_number=ACCOUNT_A)
        check.inspect(excinfo.value)


def test_a_refused_number_leaks_no_account_number(client: Client, http: HttpMock):
    with leak_check(ACCOUNT_A) as check:
        with pytest.raises(TypeError) as excinfo:
            client.get_documents(account_number=[ACCOUNT_A])  # pyright: ignore[reportArgumentType]
        check.inspect(excinfo.value)


# The area logs nothing of its own


def test_the_area_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)], [document(ID_2, account=ACCOUNT_B)])
    http.get(DOCUMENTS_URL, query={}, status=500, body="synthetic")

    with caplog.at_level(logging.DEBUG):
        client.get_documents(account_number=ACCOUNT_A)
        with pytest.raises(RequestRefusedError):
            client.get_documents()

    names = {record.name for record in caplog.records}
    assert any(name.startswith("greenrobin_stocks._request") for name in names)
    assert not any(name.startswith("greenrobin_stocks._documents") for name in names)
