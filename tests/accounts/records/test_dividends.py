"""Dividends with exact totals; and ``read_dividends_of`` for holdings and the summary.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent: the account listing, then one filtered read per account. ``read_dividends_of``
runs through the harness's ``run_routine``, so both drivers run it.
"""

import datetime
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    Dividend,
    DividendSummary,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._accounts._selection import AccountsAsked
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    ACCOUNTS,
    DIVIDENDS,
    DIVIDENDS_PAGE_2,
    FIRST,
    LISTING_REQUEST,
    NUMBERS,
    SECOND,
    THIRD,
    account_url,
    accounts,
    answer_listing,
    answer_pages,
    dividends,
    dividends_request,
    four_state_dividends,
    lettered,
    marked,
    page_link,
    sent,
    two_account_dividends,
)
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, REMOVED, edited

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
# (the argument, built afresh for each case; the error; the start of its message)
REFUSED = [
    pytest.param(lambda: "", ValueError, "account_number must be ", id="empty"),
    pytest.param(lambda: "../orders", ValueError, "account_number must be ", id="path"),
    pytest.param(lambda: 12345, TypeError, "account_number must be ", id="int"),
    pytest.param(lambda: {FIRST}, TypeError, "account_number must be ", id="set"),
    pytest.param(
        lambda: (n for n in [FIRST]), TypeError, "account_number must be ", id="generator"
    ),
    pytest.param(lambda: (), ValueError, "account_number must name ", id="empty-tuple"),
    pytest.param(lambda: [FIRST, ""], ValueError, "account_number[1] must be ", id="empty-entry"),
]
NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend names no account, or "
    "an account not asked for"
)
NO_ACCOUNT_URL = (
    "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend's account isn't an "
    "account URL"
)
READS = ["get_dividends", "get_total_dividends"]


def shared_instrument() -> str:
    """The instrument URL the captured second and third dividends share."""
    return dividends()[1]["instrument"]


def models(entries: list[dict[str, Any]]) -> list[Dividend]:
    return [build(Dividend, entry) for entry in entries]


def answer_default(http: HttpMock, *pages: list[dict[str, Any]]) -> None:
    """Register the listing, ``FIRST`` the default, and ``FIRST``'s dividends on ``pages``."""
    answer_listing(http, accounts())
    answer_pages(http, DIVIDENDS, *pages, account_numbers=FIRST)


def answer_dividends(http: HttpMock, number: str, entries: list[dict[str, Any]]) -> None:
    answer_pages(http, DIVIDENDS, entries, account_numbers=number)


def of(read: str, result: Any) -> object:
    """The dividends' ids ``get_dividends`` returned, or the total ``get_total_dividends`` did."""
    return [one.id for one in result] if read == "get_dividends" else str(result)


def test_dividends_read_the_default_accounts_dividends_with_their_kinds(
    client: Client, http: HttpMock
):
    entries = dividends()
    answer_default(http, dividends())

    result = client.get_dividends()

    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST)]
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
    answer_default(http, [edited(dividends()[0], state=state)])

    [dividend] = client.get_dividends()

    assert dividend.state == state


def test_the_total_is_the_exact_decimal_sum(client: Client, http: HttpMock):
    answer_default(http, dividends())

    total = client.get_total_dividends()

    assert type(total) is Decimal
    assert total == Decimal("0.17")
    assert str(total) == "0.17"
    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST)]


def test_only_paid_and_reinvested_amounts_count_unrounded(client: Client, http: HttpMock):
    answer_default(http, four_state_dividends())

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
    answer_default(http, entries)

    total = client.get_total_dividends()

    assert type(total) is Decimal
    assert total == 0


@pytest.mark.parametrize("state", ["paid", "reinvested"])
@pytest.mark.parametrize("amount", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_counted_dividend_with_no_amount_raises_naming_it(
    client: Client, http: HttpMock, state: str, amount: object
):
    answer_default(http, [edited(dividends()[0], state=state, amount=amount)])

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Dividend\.amount: expected a decimal number; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_total_dividends()


def test_a_pending_dividend_with_no_amount_is_not_read(client: Client, http: HttpMock):
    first, second, _ = dividends()
    answer_default(http, [first, edited(second, state="pending", amount=REMOVED)])

    assert client.get_total_dividends() == Decimal("0.05")


# The accounts given


def test_a_given_number_reads_and_sums_that_accounts_dividends(client: Client, http: HttpMock):
    _, _, third = two_account_dividends()
    answer_listing(http, accounts())
    answer_dividends(http, SECOND, [third])
    answer_dividends(http, SECOND, [third])

    kept = client.get_dividends(account_number=SECOND)
    total = client.get_total_dividends(account_number=SECOND)

    assert [dividend.id for dividend in kept] == [third["id"]]
    assert str(total) == "0.06"
    assert sent(http) == [
        LISTING_REQUEST,
        dividends_request(SECOND),
        LISTING_REQUEST,
        dividends_request(SECOND),
    ]


@pytest.mark.parametrize("read", READS)
def test_a_list_reads_each_account_once_in_the_order_given(
    client: Client, http: HttpMock, read: str
):
    first, second, third = two_account_dividends()
    answer_listing(http, accounts())
    answer_dividends(http, SECOND, [third])
    answer_dividends(http, FIRST, [first, second])

    result = getattr(client, read)(account_number=[SECOND, FIRST, SECOND])

    expected = {
        "get_dividends": [third["id"], first["id"], second["id"]],
        "get_total_dividends": "0.17",
    }
    assert of(read, result) == expected[read]
    assert sent(http) == [LISTING_REQUEST, dividends_request(SECOND), dividends_request(FIRST)]


@pytest.mark.parametrize("read", READS)
def test_an_account_with_no_dividend_gives_none_and_a_zero_total(
    client: Client, http: HttpMock, read: str
):
    answer_listing(http, accounts())
    answer_dividends(http, THIRD, [])

    result = getattr(client, read)(account_number=THIRD)

    assert of(read, result) == {"get_dividends": [], "get_total_dividends": "0"}[read]
    assert sent(http) == [LISTING_REQUEST, dividends_request(THIRD)]


@pytest.mark.parametrize("read", READS)
def test_a_number_in_another_letter_case_is_read_in_the_listings_spelling(
    client: Client, http: HttpMock, read: str
):
    entry = edited(dividends()[0], account=account_url(LETTERED_LOWER))
    answer_listing(http, lettered())
    answer_dividends(http, LETTERED, [entry])

    result = getattr(client, read)(account_number=LETTERED_LOWER)

    assert of(read, result) == {"get_dividends": [entry["id"]], "get_total_dividends": "0.05"}[read]
    assert sent(http) == [LISTING_REQUEST, dividends_request(LETTERED)]


# Dividends never drop: one of an account not asked for raises


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("owner", "given"),
    [
        pytest.param(SECOND, None, id="default-asked"),
        pytest.param(THIRD, [FIRST, SECOND], id="list-asked"),
        pytest.param("900000009", FIRST, id="unlisted"),
    ],
)
@pytest.mark.parametrize("fields", [{}, {"amount": "abc"}], ids=["readable", "unreadable"])
def test_a_dividend_of_an_account_not_asked_for_raises_and_is_never_dropped(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    read: str,
    owner: str,
    given: object,
    fields: dict[str, str],
):
    first, second, _ = dividends()
    stray = edited(second, account=account_url(owner), **fields)
    answer_listing(http, accounts())
    answer_dividends(http, FIRST, [first, stray])
    answer_dividends(http, SECOND, [])

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.status is None
    assert raised.value.body == stray
    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST)]


@pytest.mark.parametrize("read", READS)
def test_two_reads_answered_with_the_same_dividends_raise_and_never_count_them_twice(
    client: Client, http: HttpMock, read: str
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer FIRST's dividends
    entries = dividends()
    answer_listing(http, accounts())
    answer_dividends(http, FIRST, dividends())
    answer_dividends(http, SECOND, dividends())

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, read)(account_number=[FIRST, SECOND])

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == entries[0]
    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST), dividends_request(SECOND)]


# One dividend's value its model can't read


UNREADABLE = [
    pytest.param({"amount": "abc"}, "Dividend.amount: expected a decimal number", id="decimal"),
    pytest.param(
        {"paid_at": "yesterday"},
        "Dividend.paid_at: expected a timestamp with a time zone",
        id="timestamp",
    ),
]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("given", [None, FIRST], ids=["default", "given"])
@pytest.mark.parametrize(("fields", "expected"), UNREADABLE)
def test_the_asked_accounts_unreadable_dividend_raises_naming_the_field(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    read: str,
    given: str | None,
    fields: dict[str, str],
    expected: str,
):
    first, second, third = dividends()
    answer_default(http, [first, edited(second, **fields), third])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("given", [None, FIRST], ids=["default", "given"])
@pytest.mark.parametrize(
    ("account", "error", "expected"),
    [
        pytest.param(REMOVED, UnexpectedResponseError, NO_ACCOUNT_URL, id="absent"),
        pytest.param(None, UnexpectedResponseError, NO_ACCOUNT_URL, id="null"),
        pytest.param("", UnexpectedResponseError, NO_ACCOUNT_URL, id="empty"),
        pytest.param(
            "https://api.robinhood.com/x/1/", UnexpectedResponseError, NO_ACCOUNT_URL, id="path"
        ),
        pytest.param(5, UnreadableFieldError, "Dividend.account: expected a string", id="number"),
    ],
)
def test_an_unattributable_dividend_raises_on_every_path_whatever_its_account(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    read: str,
    given: str | None,
    account: object,
    error: type[Exception],
    expected: str,
):
    first, second, third = dividends()
    # Its amount is unreadable too: the account is read before anything else of it.
    answer_default(http, [first, edited(third, account=account, amount="abc"), second])

    with pytest.raises(error) as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"
    assert raised.value.__context__ is None


@pytest.mark.parametrize("read", READS)
def test_a_dividend_that_isnt_an_object_raises(client: Client, http: HttpMock, read: str):
    listed: list[Any] = [*dividends(), "dividend"]
    answer_default(http, listed)

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, read)()

    assert str(raised.value) == f"Dividend: expected a JSON object; {ANSWER_CLAUSE}"


# Refusals: the argument's form before anything is sent, the listing's before any dividend


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(("value", "error", "message"), REFUSED)
def test_a_refused_argument_raises_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    read: str,
    value: Callable[[], object],
    error: type[Exception],
    message: str,
):
    with pytest.raises(error) as raised:
        getattr(client, read)(account_number=value())

    assert str(raised.value).startswith(message)
    assert http.calls == []


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("given", "name"),
    [
        pytest.param("900000009", "account_number", id="str"),
        pytest.param([FIRST, "900000009"], "account_number[1]", id="list"),
    ],
)
def test_an_unlisted_number_raises_naming_it_after_the_listing_only(
    client: Client, http: HttpMock, read: str, given: object, name: str
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"isn't one of the accounts") as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value).startswith(f"{name} isn't one of the accounts")
    for number in (*NUMBERS, "900000009"):
        assert number not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("read", READS)
def test_no_single_default_raises_after_the_listing_only(client: Client, http: HttpMock, read: str):
    answer_listing(http, marked(False, False, False))

    with pytest.raises(DefaultAccountError):
        getattr(client, read)()

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("read", READS)
def test_a_failure_reading_the_second_account_raises_with_nothing_returned(
    client: Client, http: HttpMock, read: str
):
    answer_listing(http, accounts())
    answer_dividends(http, FIRST, dividends())
    http.get(DIVIDENDS, query={"account_numbers": SECOND}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        getattr(client, read)(account_number=[FIRST, SECOND])

    assert sent(http)[-1] == dividends_request(SECOND)


# The per-stock summary


def test_the_summary_of_what_get_dividends_returned_sends_no_request(
    client: Client, http: HttpMock
):
    answer_default(http, dividends())
    read = client.get_dividends()

    summary = client.get_dividends_by_instrument(shared_instrument(), read)

    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST)]
    assert isinstance(summary, DividendSummary)
    assert summary.dividend_rate == Decimal("0.6211111110")
    assert summary.first_dividend_amount == Decimal("0.06")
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
    assert summary.first_dividend_amount == Decimal("9.99")
    assert str(summary.amount_paid_to_date) == "0.07"


@pytest.mark.parametrize(
    ("instrument", "entries"),
    [
        pytest.param(
            "https://api.robinhood.com/instruments/00000000-0000-4000-8000-000000000000/",
            dividends(),
            id="unknown",
        ),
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
        pytest.param("", id="str"),
        pytest.param(b"", id="bytes"),
        pytest.param(bytearray(), id="bytearray"),
        pytest.param({}, id="dict"),
    ],
)
def test_empty_data_of_any_iterable_type_gives_none(
    client: Client, http: HttpMock, dividend_data: Any
):
    assert client.get_dividends_by_instrument(shared_instrument(), dividend_data) is None
    assert http.calls == []


def test_a_mapping_keyed_by_dividend_models_is_read_as_its_keys(client: Client, http: HttpMock):
    summary = client.get_dividends_by_instrument(
        shared_instrument(), dict.fromkeys(models(dividends()), "ignored")
    )

    assert summary is not None
    assert summary.amount_paid_to_date == Decimal("0.12")
    assert http.calls == []


@pytest.mark.parametrize(
    ("dividend_data", "message"),
    [
        pytest.param(
            None,
            "dividend_data must be an iterable of Dividend models, not NoneType; pass what "
            "get_dividends() returns",
            id="none",
        ),
        pytest.param(
            dividends(),
            "entry 0 of dividend_data must be a Dividend, not dict; pass what get_dividends() returns",
            id="dictionaries",
        ),
        pytest.param(
            [*models(dividends()[:1]), dividends()[1]],
            "entry 1 of dividend_data must be a Dividend, not dict; pass what get_dividends() returns",
            id="model-then-dictionary",
        ),
        pytest.param(
            "dividends",
            "dividend_data must be an iterable of Dividend models, not str; pass what "
            "get_dividends() returns",
            id="str",
        ),
        pytest.param(
            b"dividends",
            "dividend_data must be an iterable of Dividend models, not bytes; pass what "
            "get_dividends() returns",
            id="bytes",
        ),
        pytest.param(
            bytearray(b"dividends"),
            "dividend_data must be an iterable of Dividend models, not bytearray; pass what "
            "get_dividends() returns",
            id="bytearray",
        ),
        pytest.param(
            {"a": 1},
            "entry 0 of dividend_data must be a Dividend, not str; pass what get_dividends() returns",
            id="dict",
        ),
    ],
)
def test_data_that_is_not_dividend_models_raises_a_type_error(
    client: Client, http: HttpMock, dividend_data: Any, message: str
):
    with pytest.raises(TypeError) as raised:
        client.get_dividends_by_instrument(shared_instrument(), dividend_data)

    assert raised.value.args == (message,)
    assert http.calls == []


def test_the_summary_raw_holds_the_three_written_figures(client: Client, http: HttpMock):
    summary = client.get_dividends_by_instrument(shared_instrument(), models(dividends()))

    assert summary is not None
    assert summary.raw == {
        "dividend_rate": "0.6211111110",
        "first_dividend_amount": "0.06",
        "amount_paid_to_date": "0.12",
    }


@pytest.mark.parametrize("read", READS)
def test_two_pages_are_read_in_order(client: Client, http: HttpMock, read: str):
    first, second, third = dividends()
    answer_default(http, [first], [second, third])

    result = getattr(client, read)()

    expected = {
        "get_dividends": [e["id"] for e in (first, second, third)],
        "get_total_dividends": "0.17",
    }
    assert of(read, result) == expected[read]
    assert sent(http) == [LISTING_REQUEST, dividends_request(FIRST), DIVIDENDS_PAGE_2]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("second_page", "error"),
    [
        pytest.param({"status": 500, "json": {}}, RequestRefusedError, id="failed"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_bad_second_page_raises_with_nothing_returned(
    client: Client, http: HttpMock, read: str, second_page: dict[str, Any], error: type[Exception]
):
    answer_listing(http, accounts())
    http.get(
        DIVIDENDS,
        query={"account_numbers": FIRST},
        json={"next": page_link(DIVIDENDS), "results": dividends()},
    )
    http.get(page_link(DIVIDENDS), **second_page)

    with pytest.raises(error):
        getattr(client, read)()


def test_an_empty_results_gives_an_empty_list_and_a_zero_total(client: Client, http: HttpMock):
    answer_default(http, [])
    answer_default(http, [])

    assert client.get_dividends() == []
    total = client.get_total_dividends()
    assert type(total) is Decimal
    assert total == 0


# read_dividends_of, the holdings and summary routine, on both drivers


def test_read_dividends_of_reads_each_account_asked_filtered_in_order(
    client: Client, http: HttpMock
):
    first, second, third = two_account_dividends()
    answer_pages(http, DIVIDENDS, [third], account_numbers=SECOND)
    answer_pages(http, DIVIDENDS, [first], [second], account_numbers=FIRST)
    asked = AccountsAsked(asked=(SECOND, FIRST), listed=())

    result = run_routine(client, _records.read_dividends_of(client._state, asked))

    assert [dividend.id for dividend in result] == [third["id"], first["id"], second["id"]]
    assert sent(http) == [dividends_request(SECOND), dividends_request(FIRST), DIVIDENDS_PAGE_2]


@pytest.mark.parametrize(
    ("listed", "kept"),
    [pytest.param((), False, id="exact"), pytest.param((*NUMBERS, LETTERED), True, id="listed")],
)
def test_read_dividends_of_matches_another_letter_case_only_against_a_listing(
    client: Client, http: HttpMock, listed: tuple[str, ...], kept: bool
):
    entry = edited(dividends()[0], account=f"{ACCOUNTS}{LETTERED_LOWER}")
    answer_pages(http, DIVIDENDS, [entry], account_numbers=LETTERED)
    asked = AccountsAsked(asked=(LETTERED,), listed=listed)

    run = _records.read_dividends_of(client._state, asked)

    if kept:
        assert [dividend.raw for dividend in run_routine(client, run)] == [entry]
    else:
        with pytest.raises(
            UnexpectedResponseError,
            match="a dividend names no account, or an account not asked for",
        ):
            run_routine(client, run)


def test_read_dividends_of_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    http.get(
        DIVIDENDS,
        query={"account_numbers": FIRST},
        json={"next": page_link(DIVIDENDS), "results": dividends()},
    )
    http.get(page_link(DIVIDENDS), status=500, json={})
    asked = AccountsAsked(asked=(FIRST,), listed=())

    with pytest.raises(RequestRefusedError):
        run_routine(client, _records.read_dividends_of(client._state, asked))
