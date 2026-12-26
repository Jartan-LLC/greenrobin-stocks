"""The document list: models, every page, the accounts' documents, failures raising."""

import datetime
import logging
import re
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    Document,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import API, HttpMock
from tests.documents.account_documents.support import (
    ACCOUNT_A,
    ACCOUNT_B,
    DOCUMENTS_URL,
    ID_1,
    ID_2,
    ID_3,
    ID_4,
    LISTING,
    RECORDED_ACCOUNT,
    answer_listing,
    document,
    fixture_page,
    page,
    page_link,
    register_pages,
    sent,
)
from tests.request.leak_check import leak_check
from tests.support import ANSWER_CLAUSE, LETTERED_QR9, REMOVED

pytestmark = pytest.mark.unit

OFFSET = datetime.timezone(datetime.timedelta(hours=-5))


# The committed page reads as one Document


def test_the_committed_page_reads_as_one_document(client: Client, http: HttpMock):
    payload = fixture_page()
    answer_listing(http, RECORDED_ACCOUNT)
    http.get(DOCUMENTS_URL, query={}, json=payload)
    item = payload["results"][0]

    result = client.get_documents()

    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]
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
        LISTING,
        f"GET {DOCUMENTS_URL}",
        f"GET {page_link(2)}",
        f"GET {page_link(3)}",
    ]


# No documents reads []


def test_no_documents_reads_an_empty_list(client: Client, http: HttpMock):
    register_pages(http, [])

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
    answer_listing(http, ACCOUNT_A)
    http.get(DOCUMENTS_URL, query={}, json=page([document(ID_1)], page_link(2)))
    http.get(DOCUMENTS_URL, query={"cursor": "2"}, **reply)

    with pytest.raises(expected):
        client.get_documents()


def test_an_unreadable_document_raises_naming_the_field(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1), document(ID_2, created_at="yesterday")])

    with pytest.raises(UnreadableFieldError, match=r"^Document\.created_at: "):
        client.get_documents()


# Without account_number, the default account's documents, from the same request


def test_without_a_number_only_the_default_accounts_documents_are_kept(
    client: Client, http: HttpMock
):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_B), document(ID_2, account=ACCOUNT_A)],
        [document(ID_3, account=ACCOUNT_A), document(ID_4, account=ACCOUNT_B)],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    result = client.get_documents()

    assert [d.id for d in result] == [ID_2, ID_3]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}", f"GET {page_link(2)}"]


def test_without_a_marked_default_nothing_but_the_listing_is_read(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1)], listed=())
    answer_listing(http)

    with pytest.raises(DefaultAccountError):
        client.get_documents()

    assert sent(http) == [LISTING]


# One account's documents, from the same request


def test_one_accounts_documents_are_kept_in_list_order(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B)],
        [document(ID_3, account=ACCOUNT_A), document(ID_4, account=ACCOUNT_B)],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    result = client.get_documents(account_number=ACCOUNT_A)

    assert [d.id for d in result] == [ID_1, ID_3]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}", f"GET {page_link(2)}"]


def test_the_other_accounts_documents_are_kept_for_its_number(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B)],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    result = client.get_documents(account_number=ACCOUNT_B)

    assert [d.id for d in result] == [ID_2]


# Several accounts' documents, from one read, in the order of the accounts given


def test_the_accounts_given_are_kept_in_their_order_from_one_read(client: Client, http: HttpMock):
    register_pages(
        http,
        [
            document(ID_1, account=ACCOUNT_A),
            document(ID_2, account=LETTERED_QR9),
            document(ID_3, account=ACCOUNT_A),
            document(ID_4, account=LETTERED_QR9.lower()),
        ],
        listed=(ACCOUNT_A, LETTERED_QR9),
    )

    result = client.get_documents(account_number=[LETTERED_QR9, ACCOUNT_A])

    assert [d.id for d in result] == [ID_2, ID_4, ID_1, ID_3]
    assert sent(http) == [LISTING, f"GET {DOCUMENTS_URL}"]


def test_an_account_given_twice_is_kept_once(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B)],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    result = client.get_documents(account_number=(ACCOUNT_B, ACCOUNT_A, ACCOUNT_B))

    assert [d.id for d in result] == [ID_2, ID_1]


# A number no document names reads []


def test_a_number_no_document_names_reads_an_empty_list(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)], listed=(ACCOUNT_A, ACCOUNT_B))

    assert client.get_documents(account_number=ACCOUNT_B) == []


# A number or a form the call refuses


@pytest.mark.parametrize("number", ["", "1234-5678"], ids=["empty", "not-alphanumeric"])
def test_a_number_naming_no_account_raises_before_any_request(
    client: Client, http: HttpMock, number: str
):
    with pytest.raises(
        ValueError,
        match=r"^account_number must be one or more ASCII letters and digits; the value isn't shown$",
    ):
        client.get_documents(account_number=number)

    assert http.calls == []


@pytest.mark.parametrize(
    ("number", "error", "message"),
    [
        pytest.param(
            {ACCOUNT_A},
            TypeError,
            r"^account_number must be a string of ASCII letters and digits, or a sequence "
            r"of them, not set$",
            id="set",
        ),
        pytest.param(
            [],
            ValueError,
            r"^account_number must name at least one account when it is a sequence$",
            id="empty-list",
        ),
        pytest.param(
            [ACCOUNT_A, "12-34"],
            ValueError,
            r"^account_number\[1\] must be one or more ASCII letters and digits; the value isn't shown$",
            id="malformed-entry",
        ),
    ],
)
def test_a_form_the_call_refuses_raises_before_any_request(
    client: Client, http: HttpMock, number: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.get_documents(account_number=number)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize(
    ("number", "named"),
    [
        pytest.param("23456789", "account_number", id="number"),
        pytest.param([ACCOUNT_A, "23456789"], r"account_number\[1\]", id="list-entry"),
    ],
)
def test_an_unlisted_number_raises_after_the_listing_alone(
    client: Client, http: HttpMock, number: object, named: str
):
    register_pages(http, [document(ID_1, account=ACCOUNT_A)])

    with pytest.raises(
        ValueError, match=rf"^{named} isn't one of the accounts Robinhood lists for this login$"
    ):
        client.get_documents(account_number=number)  # pyright: ignore[reportArgumentType]

    assert sent(http) == [LISTING]


# The number is compared whole


@pytest.mark.parametrize("number", ["23456789", "12345678"], ids=["proper-suffix", "proper-prefix"])
def test_a_part_of_the_number_matches_nothing(client: Client, http: HttpMock, number: str):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_A)],
        listed=(ACCOUNT_A, number),
    )

    assert client.get_documents(account_number=number) == []


# A number in another letter case counts as the listed account


@pytest.mark.parametrize(
    "given", [LETTERED_QR9, LETTERED_QR9.lower()], ids=["as-listed", "other-case"]
)
def test_a_document_naming_the_account_in_another_letter_case_is_kept(
    client: Client, http: HttpMock, given: str
):
    register_pages(
        http,
        [
            document(ID_1, account=LETTERED_QR9.lower()),
            document(ID_2, account=ACCOUNT_A),
            document(ID_3, account=LETTERED_QR9),
        ],
        listed=(ACCOUNT_A, LETTERED_QR9),
    )

    assert [d.id for d in client.get_documents(account_number=given)] == [ID_1, ID_3]


def test_the_letter_case_of_the_number_matches_as_written(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1, account=LETTERED_QR9)], listed=(LETTERED_QR9,))

    assert [d.id for d in client.get_documents(account_number=LETTERED_QR9)] == [ID_1]


def test_two_listed_spellings_each_keep_only_their_own(client: Client, http: HttpMock):
    lower = LETTERED_QR9.lower()
    mixed = LETTERED_QR9[:2] + lower[2:]
    register_pages(
        http,
        [
            document(ID_1, account=lower),
            document(ID_2, account=LETTERED_QR9),
            document(ID_3, account=mixed),
        ],
        listed=(LETTERED_QR9, lower),
    )

    assert [d.id for d in client.get_documents(account_number=LETTERED_QR9)] == [ID_2]
    assert [d.id for d in client.get_documents(account_number=[lower, LETTERED_QR9])] == [
        ID_1,
        ID_2,
    ]


# A document that names no account is left out, on every path


@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["removed", "null", "empty"])
def test_a_document_with_no_account_is_left_out(client: Client, http: HttpMock, absent: object):
    item = document(ID_1)
    if absent is REMOVED:
        del item["account"]
    else:
        item["account"] = absent
    register_pages(http, [item, document(ID_2)])

    assert [d.id for d in client.get_documents(account_number=ACCOUNT_A)] == [ID_2]
    assert [d.id for d in client.get_documents()] == [ID_2]


# An account that isn't empty and isn't an account URL raises, on every path


@pytest.mark.parametrize(
    "account",
    [
        pytest.param("https://[::1/accounts/123456789/", id="unparsable"),
        pytest.param("https://robinhood", id="no-path"),
        pytest.param(f"{API}/documents/{ACCOUNT_A}/", id="not-accounts"),
        pytest.param(f"{API}/accounts/{ACCOUNT_A}/positions/", id="longer-path"),
        pytest.param(f"{API}/accounts/1234-5678/", id="not-letters-and-digits"),
        pytest.param(ACCOUNT_A, id="bare-number"),
    ],
)
@pytest.mark.parametrize(
    "options", [{}, {"account_number": ACCOUNT_A}], ids=["no-number", "number"]
)
def test_an_account_that_isnt_an_account_url_raises(
    client: Client, http: HttpMock, account: str, options: dict[str, Any]
):
    documents = [document(ID_1), document(ID_2)]
    documents[1]["account"] = account
    register_pages(http, documents)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {DOCUMENTS_URL}: a document's account isn't an account "
            rf"URL; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.get_documents(**options)

    assert raised.value.status is None
    assert raised.value.body == documents[1]


# Only the asked accounts' documents are read into models


def test_another_accounts_unreadable_document_stops_nothing(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_A), document(ID_2, account=ACCOUNT_B, created_at="x")],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    assert [d.id for d in client.get_documents(account_number=ACCOUNT_A)] == [ID_1]
    assert [d.id for d in client.get_documents()] == [ID_1]


def test_the_accounts_unreadable_document_raises(client: Client, http: HttpMock):
    register_pages(
        http,
        [document(ID_1, account=ACCOUNT_B), document(ID_2, account=ACCOUNT_A, created_at="x")],
        listed=(ACCOUNT_A, ACCOUNT_B),
    )

    with pytest.raises(UnreadableFieldError, match=r"^Document\.created_at: "):
        client.get_documents(account_number=ACCOUNT_A)


@pytest.mark.parametrize(
    ("account", "message"),
    [
        pytest.param(
            5, rf"^Document\.account: expected a string; {re.escape(ANSWER_CLAUSE)}$", id="account"
        ),
        pytest.param(
            None,
            rf"^Document: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="not-an-object",
        ),
    ],
)
@pytest.mark.parametrize(
    "options", [{}, {"account_number": ACCOUNT_A}], ids=["no-number", "number"]
)
def test_a_record_whose_account_cant_be_read_raises(
    client: Client, http: HttpMock, account: object, message: str, options: dict[str, Any]
):
    record: Any = 5 if account is None else {**document(ID_2), "account": account}
    register_pages(http, [document(ID_1, account=ACCOUNT_A), record])

    with pytest.raises(UnreadableFieldError, match=message):
        client.get_documents(**options)


@pytest.mark.parametrize(
    ("number", "type_name"), [(123456789, "int"), (b"123456789", "bytes")], ids=["int", "bytes"]
)
def test_a_number_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, number: object, type_name: str
):
    with pytest.raises(
        TypeError,
        match=(
            r"^account_number must be a string of ASCII letters and digits, or a sequence "
            rf"of them, not {type_name}$"
        ),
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
    answer_listing(http, ACCOUNT_A)
    http.get(DOCUMENTS_URL, query={}, json=page([document(ID_1)], page_link(2)))
    http.get(DOCUMENTS_URL, query={"cursor": "2"}, status=500, body="synthetic")

    with leak_check(ACCOUNT_A) as check:
        with pytest.raises(RequestRefusedError) as excinfo:
            client.get_documents(account_number=ACCOUNT_A)
        check.inspect(excinfo.value)


def test_a_refused_number_leaks_no_account_number(client: Client, http: HttpMock):
    with leak_check(ACCOUNT_A) as check:
        with pytest.raises(TypeError) as excinfo:
            client.get_documents(account_number={ACCOUNT_A})  # pyright: ignore[reportArgumentType]
        check.inspect(excinfo.value)


def test_an_unlisted_number_leaks_no_account_number(client: Client, http: HttpMock):
    register_pages(http, [document(ID_1)])

    with leak_check(ACCOUNT_B) as check:
        with pytest.raises(ValueError, match="isn't one of the accounts") as excinfo:
            client.get_documents(account_number=ACCOUNT_B)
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
