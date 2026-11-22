"""Dividends with exact totals; and ``read_dividends_of`` for holdings and the summary.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent; ``read_dividends_of`` runs through each client's ``_run``, so both drivers run
it.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    Dividend,
    DividendSummary,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._records import read_dividends_of
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    ABSENT,
    DIVIDENDS,
    DIVIDENDS_PAGE_2,
    DIVIDENDS_REQUEST,
    FIRST,
    SECOND,
    THIRD,
    account_url,
    answer_pages,
    dividends,
    edited,
    four_state_dividends,
    page_link,
    sent,
    two_account_dividends,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

PAID = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
DAY = datetime.date(2026, 1, 2)
NUMBER_FIELDS = (
    "amount",
    "gross_amount",
    "fee",
    "rate",
    "position",
    "withholding",
    "nra_withholding",
)
REFUSED = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param(12345, TypeError, id="int"),
]
TYPE_ERROR = (
    r"^dividend_data must be an iterable of Dividend models: pass what get_dividends\(\) "
    r"returns$"
)


def shared_instrument() -> str:
    """The instrument URL the captured second and third dividends share."""
    return dividends()[1]["instrument"]


def models(entries: list[dict[str, Any]]) -> list[Dividend]:
    return [build(Dividend, entry) for entry in entries]


def test_dividends_read_every_dividend_with_their_kinds(client: Client, http: HttpMock):
    entries = dividends()
    answer_pages(http, DIVIDENDS, dividends())

    result = client.get_dividends()

    assert sent(http) == [DIVIDENDS_REQUEST]
    assert [dividend.id for dividend in result] == [entry["id"] for entry in entries]
    for dividend, entry in zip(result, entries, strict=True):
        assert isinstance(dividend, Dividend)
        for name in ("url", "account", "instrument", "state"):
            assert getattr(dividend, name) == entry[name], name
        for name in NUMBER_FIELDS:
            value = getattr(dividend, name)
            assert isinstance(value, Decimal), name
            assert value == Decimal(entry[name]), name
        assert (dividend.record_date, dividend.payable_date, dividend.ex_dividend_date) == (
            DAY,
            DAY,
            DAY,
        )
        assert dividend.paid_at == PAID
        assert dividend.drip_enabled is False
        assert dividend.raw == entry
    assert [dividend.rate for dividend in result] == [
        Decimal("0.5000000000"),
        Decimal("0.6211111110"),
        Decimal("0.6211111110"),
    ]


@pytest.mark.parametrize("state", ["pending", "voided", "something_new"])
def test_any_state_reads_as_text(client: Client, http: HttpMock, state: str):
    answer_pages(http, DIVIDENDS, [edited(dividends()[0], state=state)])

    [dividend] = client.get_dividends()

    assert dividend.state == state


def test_the_total_is_the_exact_decimal_sum(client: Client, http: HttpMock):
    answer_pages(http, DIVIDENDS, dividends())

    total = client.get_total_dividends()

    assert type(total) is Decimal
    assert total == Decimal("0.17")
    assert str(total) == "0.17"
    assert sent(http) == [DIVIDENDS_REQUEST]


def test_only_paid_and_reinvested_amounts_count_unrounded(client: Client, http: HttpMock):
    answer_pages(http, DIVIDENDS, four_state_dividends())

    assert str(client.get_total_dividends()) == "0.1333"


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param([], id="none"),
        pytest.param([edited(dividends()[0], state="pending")], id="only-pending"),
    ],
)
def test_nothing_counted_totals_a_decimal_zero(
    client: Client, http: HttpMock, entries: list[dict[str, Any]]
):
    answer_pages(http, DIVIDENDS, entries)

    total = client.get_total_dividends()

    assert type(total) is Decimal
    assert total == 0


@pytest.mark.parametrize("state", ["paid", "reinvested"])
@pytest.mark.parametrize("amount", [ABSENT, None, ""], ids=["absent", "null", "empty"])
def test_a_counted_dividend_with_no_amount_raises_naming_it(
    client: Client, http: HttpMock, state: str, amount: object
):
    answer_pages(http, DIVIDENDS, [edited(dividends()[0], state=state, amount=amount)])

    with pytest.raises(
        UnreadableFieldError, match=r"^Dividend\.amount: expected a decimal number$"
    ):
        client.get_total_dividends()


def test_a_pending_dividend_with_no_amount_is_not_read(client: Client, http: HttpMock):
    first, second, _ = dividends()
    answer_pages(http, DIVIDENDS, [first, edited(second, state="pending", amount=ABSENT)])

    assert client.get_total_dividends() == Decimal("0.05")


def test_a_given_number_keeps_and_sums_that_accounts_dividends(client: Client, http: HttpMock):
    first, second, _ = two_account_dividends()
    answer_pages(http, DIVIDENDS, two_account_dividends())
    answer_pages(http, DIVIDENDS, two_account_dividends())

    kept = client.get_dividends(account_number=FIRST)
    total = client.get_total_dividends(account_number=FIRST)

    assert [dividend.id for dividend in kept] == [first["id"], second["id"]]
    assert str(total) == "0.11"
    assert sent(http) == [DIVIDENDS_REQUEST, DIVIDENDS_REQUEST]


def test_no_number_keeps_and_sums_every_accounts_dividends(client: Client, http: HttpMock):
    answer_pages(http, DIVIDENDS, two_account_dividends())
    answer_pages(http, DIVIDENDS, two_account_dividends())

    every = client.get_dividends()
    total = client.get_total_dividends()

    assert [dividend.account for dividend in every] == [
        account_url(FIRST),
        account_url(FIRST),
        account_url(SECOND),
    ]
    assert str(total) == "0.17"


def test_a_number_no_dividend_names_gives_no_dividend_and_a_zero_total(
    client: Client, http: HttpMock
):
    answer_pages(http, DIVIDENDS, two_account_dividends())
    answer_pages(http, DIVIDENDS, two_account_dividends())

    kept = client.get_dividends(account_number=THIRD)
    total = client.get_total_dividends(account_number=THIRD)

    assert kept == []
    assert (type(total), total) == (Decimal, 0)
    assert sent(http) == [DIVIDENDS_REQUEST, DIVIDENDS_REQUEST]


# One dividend's value its model can't read


UNREADABLE = [
    pytest.param({"amount": "abc"}, "Dividend.amount: expected a decimal number", id="decimal"),
    pytest.param(
        {"paid_at": "yesterday"},
        "Dividend.paid_at: expected a timestamp with a time zone",
        id="timestamp",
    ),
]
NARROWING = ["get_dividends", "get_total_dividends"]


@pytest.mark.parametrize("method", NARROWING)
@pytest.mark.parametrize(("fields", "_"), UNREADABLE)
def test_another_accounts_unreadable_dividend_is_left_out_with_a_number(
    client: Client, http: HttpMock, method: str, fields: dict[str, str], _: str
):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [first, edited(third, **fields), second])

    result = getattr(client, method)(account_number=FIRST)

    expected = {"get_dividends": [first["id"], second["id"]], "get_total_dividends": "0.11"}
    got = [one.id for one in result] if method == "get_dividends" else str(result)
    assert got == expected[method]
    assert sent(http) == [DIVIDENDS_REQUEST]


@pytest.mark.parametrize("method", NARROWING)
@pytest.mark.parametrize(("fields", "expected"), UNREADABLE)
def test_the_asked_accounts_unreadable_dividend_raises_naming_the_field(
    client: Client, http: HttpMock, method: str, fields: dict[str, str], expected: str
):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [first, edited(second, **fields), third])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, method)(account_number=FIRST)

    assert str(raised.value) == expected


@pytest.mark.parametrize("method", NARROWING)
@pytest.mark.parametrize(
    ("account", "expected"),
    [
        pytest.param(ABSENT, "Dividend.account: expected an account URL", id="absent"),
        pytest.param(None, "Dividend.account: expected an account URL", id="null"),
        pytest.param("", "Dividend.account: expected an account URL", id="empty"),
        pytest.param(
            "https://api.robinhood.com/x/1/", "Dividend.account: expected an account URL", id="path"
        ),
        pytest.param(5, "Dividend.account: expected a string", id="number"),
    ],
)
def test_an_unattributable_dividend_raises_with_a_number_whatever_its_account(
    client: Client, http: HttpMock, method: str, account: object, expected: str
):
    first, second, third = two_account_dividends()
    # Its amount is unreadable too: the account is read before anything else of it.
    answer_pages(http, DIVIDENDS, [first, edited(third, account=account, amount="abc"), second])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, method)(account_number=FIRST)

    assert str(raised.value) == expected
    assert raised.value.__context__ is None


@pytest.mark.parametrize("method", NARROWING)
def test_a_dividend_that_isnt_an_object_raises_with_a_number(
    client: Client, http: HttpMock, method: str
):
    listed: list[Any] = [*two_account_dividends(), "dividend"]
    answer_pages(http, DIVIDENDS, listed)

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, method)(account_number=FIRST)

    assert str(raised.value) == "Dividend: expected a JSON object"


@pytest.mark.parametrize("method", NARROWING)
def test_without_a_number_any_unreadable_dividend_raises(
    client: Client, http: HttpMock, method: str
):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [first, second, edited(third, amount="abc")])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, method)()

    assert str(raised.value) == "Dividend.amount: expected a decimal number"


@pytest.mark.parametrize("method", ["get_dividends", "get_total_dividends"])
@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, method: str, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        getattr(client, method)(account_number=value)

    assert http.calls == []


def test_the_summary_of_what_get_dividends_returned_sends_no_request(
    client: Client, http: HttpMock
):
    answer_pages(http, DIVIDENDS, dividends())
    read = client.get_dividends()

    summary = client.get_dividends_by_instrument(shared_instrument(), read)

    assert sent(http) == [DIVIDENDS_REQUEST]
    assert isinstance(summary, DividendSummary)
    assert summary.dividend_rate == Decimal("0.6211111110")
    assert summary.total_dividend == Decimal("0.06")
    assert summary.amount_paid_to_date == Decimal("0.12")


def test_the_summary_of_a_local_list_sends_nothing(client: Client, http: HttpMock):
    summary = client.get_dividends_by_instrument(shared_instrument(), iter(models(dividends())))

    assert summary is not None
    assert summary.amount_paid_to_date == Decimal("0.12")
    assert http.calls == []


def test_the_first_listed_dividend_gives_rate_and_amount_whatever_its_state(
    client: Client, http: HttpMock
):
    instrument = shared_instrument()
    first, second, third = dividends()
    entries = [
        edited(first, instrument=instrument, state="pending", rate="0.25", amount="9.99"),
        edited(second, state="paid", amount="0.07"),
        edited(third, state="voided", amount="3.00"),
    ]

    summary = client.get_dividends_by_instrument(instrument, models(entries))

    assert summary is not None
    assert summary.dividend_rate == Decimal("0.25")
    assert summary.total_dividend == Decimal("9.99")
    assert str(summary.amount_paid_to_date) == "0.07"


@pytest.mark.parametrize(
    ("instrument", "entries"),
    [
        pytest.param("https://api.robinhood.com/instruments/unknown/", dividends(), id="unknown"),
        pytest.param(dividends()[1]["instrument"], [], id="empty"),
    ],
)
def test_no_matching_dividend_gives_none(
    client: Client, http: HttpMock, instrument: str, entries: list[dict[str, Any]]
):
    assert client.get_dividends_by_instrument(instrument, models(entries)) is None
    assert http.calls == []


@pytest.mark.parametrize(
    "dividend_data",
    [
        pytest.param(None, id="none"),
        pytest.param(dividends(), id="dictionaries"),
        pytest.param("dividends", id="str"),
    ],
)
def test_data_that_is_not_dividend_models_raises_a_type_error(
    client: Client, http: HttpMock, dividend_data: Any
):
    with pytest.raises(TypeError, match=TYPE_ERROR):
        client.get_dividends_by_instrument(shared_instrument(), dividend_data)

    assert http.calls == []


def test_the_summary_raw_holds_the_three_written_figures(client: Client, http: HttpMock):
    summary = client.get_dividends_by_instrument(shared_instrument(), models(dividends()))

    assert summary is not None
    assert summary.raw == {
        "dividend_rate": "0.6211111110",
        "total_dividend": "0.06",
        "amount_paid_to_date": "0.12",
    }


@pytest.mark.parametrize("method", ["get_dividends", "get_total_dividends"])
def test_two_pages_are_read_in_order(client: Client, http: HttpMock, method: str):
    first, second, third = dividends()
    answer_pages(http, DIVIDENDS, [first], [second, third])

    result = getattr(client, method)()

    if method == "get_dividends":
        assert [dividend.id for dividend in result] == [e["id"] for e in (first, second, third)]
    else:
        assert str(result) == "0.17"
    assert sent(http) == [DIVIDENDS_REQUEST, DIVIDENDS_PAGE_2]


@pytest.mark.parametrize("method", ["get_dividends", "get_total_dividends"])
@pytest.mark.parametrize(
    ("second_page", "error"),
    [
        pytest.param({"status": 500, "json": {}}, RequestRefusedError, id="failed"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_bad_second_page_raises_with_nothing_returned(
    client: Client, http: HttpMock, method: str, second_page: dict[str, Any], error: type[Exception]
):
    http.get(DIVIDENDS, query={}, json={"next": page_link(DIVIDENDS), "results": dividends()})
    http.get(page_link(DIVIDENDS), **second_page)

    with pytest.raises(error):
        getattr(client, method)()


def test_an_empty_results_gives_an_empty_list_and_a_zero_total(client: Client, http: HttpMock):
    answer_pages(http, DIVIDENDS, [])
    answer_pages(http, DIVIDENDS, [])

    assert client.get_dividends() == []
    total = client.get_total_dividends()
    assert type(total) is Decimal
    assert total == 0


# read_dividends_of, the holdings and summary routine, on both drivers


def test_read_dividends_of_reads_every_page_once_keeping_the_accounts_asked(
    client: Client, http: HttpMock
):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [first, second], [third])

    result = client._run(read_dividends_of(client._state, [FIRST, SECOND]))

    assert [dividend.id for dividend in result[FIRST]] == [first["id"], second["id"]]
    assert [dividend.id for dividend in result[SECOND]] == [third["id"]]
    assert sent(http) == [DIVIDENDS_REQUEST, DIVIDENDS_PAGE_2]


def test_read_dividends_of_builds_only_the_accounts_asked(client: Client, http: HttpMock):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [first, second, edited(third, amount="abc")])

    result = client._run(read_dividends_of(client._state, [FIRST]))

    assert list(result) == [FIRST]
    assert [dividend.id for dividend in result[FIRST]] == [first["id"], second["id"]]


def test_read_dividends_of_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    http.get(DIVIDENDS, query={}, json={"next": page_link(DIVIDENDS), "results": dividends()})
    http.get(page_link(DIVIDENDS), status=500, json={})

    with pytest.raises(RequestRefusedError):
        client._run(read_dividends_of(client._state, [FIRST]))
