"""The single-account reads refuse an answer that names another account, or none.

An order lot, the day-trade record, the portfolio history and the portfolio each echo the
account they are of. Each read checks that echo against the account it was sent for, as the
listing it read spells it, ignoring letter case as a given number is matched. An answer naming
another listed account, or none, raises ``UnexpectedResponseError`` with ``status`` ``None`` and
the record as ``body``, after one read past the listing. Every case runs on ``Client`` and
``AsyncClient`` through the harness.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, UnexpectedResponseError
from tests.accounts.history import support as history
from tests.accounts.records.lot_support import (
    ORDER_ID,
    closed_lot,
    day_trades_url,
    order_lot_query,
    order_lots_request,
    order_lots_url,
    selected_lot,
)
from tests.accounts.records.support import (
    FIRST,
    LISTING_REQUEST,
    PORTFOLIOS,
    SECOND,
    THIRD,
    account_url,
    accounts,
    answer_listing,
    answer_pages,
    get,
    load,
    portfolio,
    sent,
)
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, REMOVED, edited

pytestmark = pytest.mark.unit

# A record's echo that isn't the account read: another listed account, or none.
NOT_THE_ACCOUNT_READ = [
    pytest.param(THIRD, id="another-account"),
    pytest.param(None, id="null"),
    pytest.param(REMOVED, id="absent"),
]
ORDER_READS = [
    pytest.param(("get_selected_tax_lots", "selected"), id="selected"),
    pytest.param(("get_closed_tax_lots", "closed"), id="closed"),
]
NOT_ASKED = "{record} names no account, or an account not asked for"


def lot(kind: str, number: str = SECOND) -> dict[str, Any]:
    return selected_lot(1, number) if kind == "selected" else closed_lot(1, number)


def day_trades(number: str = SECOND) -> dict[str, Any]:
    return {**load("day_trades"), "account_number": number}


def lettered_listing() -> list[dict[str, Any]]:
    first, second, third = accounts()
    return [first, edited(second, account_number=LETTERED), third]


def assert_refused(raised_error: pytest.ExceptionInfo[Any], record: str, body: object) -> None:
    assert raised_error.value.status is None
    assert raised_error.value.body == body
    assert str(raised_error.value).endswith(f": {NOT_ASKED.format(record=record)}; {ANSWER_CLAUSE}")


# The order lots


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize("echo", NOT_THE_ACCOUNT_READ)
def test_an_order_lot_naming_another_account_raises_after_one_lot_read(
    client: Client, http: HttpMock, read: tuple[str, str], echo: object
):
    method, kind = read
    foreign = edited(lot(kind), account_number=echo)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url(kind), [lot(kind), foreign], **order_lot_query(SECOND))

    with pytest.raises(UnexpectedResponseError) as raised_error:
        getattr(client, method)(ORDER_ID, account_number=SECOND)

    assert_refused(raised_error, "a lot", foreign)
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, SECOND)]


@pytest.mark.parametrize("read", ORDER_READS)
def test_an_order_lot_of_another_account_than_the_default_raises(
    client: Client, http: HttpMock, read: tuple[str, str]
):
    method, kind = read
    foreign = lot(kind, SECOND)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url(kind), [foreign], **order_lot_query(FIRST))

    with pytest.raises(UnexpectedResponseError) as raised_error:
        getattr(client, method)(ORDER_ID)

    assert_refused(raised_error, "a lot", foreign)
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, FIRST)]


@pytest.mark.parametrize("read", ORDER_READS)
def test_an_order_lot_naming_the_account_in_another_letter_case_reads(
    client: Client, http: HttpMock, read: tuple[str, str]
):
    method, kind = read
    entry = lot(kind, LETTERED_LOWER)
    answer_listing(http, lettered_listing())
    answer_pages(http, order_lots_url(kind), [entry], **order_lot_query(LETTERED))

    result = getattr(client, method)(ORDER_ID, account_number=LETTERED)

    assert [each.raw for each in result] == [entry]
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, LETTERED)]


# The day-trade record


@pytest.mark.parametrize("echo", NOT_THE_ACCOUNT_READ)
def test_a_day_trade_record_naming_another_account_raises_after_one_read(
    client: Client, http: HttpMock, echo: object
):
    record = edited(day_trades(SECOND), account_number=echo)
    answer_listing(http, accounts())
    http.get(day_trades_url(SECOND), json=record)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_day_trades(account_number=SECOND)

    assert_refused(raised_error, "the day-trade record", record)
    assert sent(http) == [LISTING_REQUEST, get(day_trades_url(SECOND))]


def test_the_default_accounts_day_trade_record_naming_another_account_raises(
    client: Client, http: HttpMock
):
    record = day_trades(SECOND)
    answer_listing(http, accounts())
    http.get(day_trades_url(FIRST), json=record)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_day_trades()

    assert_refused(raised_error, "the day-trade record", record)
    assert sent(http) == [LISTING_REQUEST, get(day_trades_url(FIRST))]


def test_a_day_trade_record_naming_the_account_in_another_letter_case_reads(
    client: Client, http: HttpMock
):
    record = day_trades(LETTERED_LOWER)
    answer_listing(http, lettered_listing())
    http.get(day_trades_url(LETTERED), json=record)

    result = client.get_day_trades(account_number=LETTERED)

    assert result.raw == record
    assert sent(http) == [LISTING_REQUEST, get(day_trades_url(LETTERED))]


# The portfolio history


@pytest.mark.parametrize(
    "echo",
    [
        pytest.param(history.THIRD, id="another-account"),
        pytest.param(None, id="null"),
        pytest.param(REMOVED, id="absent"),
    ],
)
def test_a_history_naming_another_account_raises_after_one_read(
    client: Client, http: HttpMock, echo: object
):
    answer = edited(history.chart(history.OTHER), account_number=echo)
    history.register_listing(http, history.listing())
    history.register_history(http, history.OTHER, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_historical_portfolio(account_number=history.OTHER)

    assert_refused(raised_error, "the portfolio history", answer)
    assert history.sent(http) == [history.LISTING_REQUEST, history.history_request(history.OTHER)]


def test_the_default_accounts_history_naming_another_account_raises(client: Client, http: HttpMock):
    answer = history.chart(history.OTHER)
    history.register_listing(http, history.listing())
    history.register_history(http, history.DEFAULT, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_historical_portfolio()

    assert_refused(raised_error, "the portfolio history", answer)
    assert history.sent(http) == [history.LISTING_REQUEST, history.history_request(history.DEFAULT)]


def test_a_history_naming_another_account_is_refused_before_its_span_list_is_checked(
    client: Client, http: HttpMock
):
    answer = history.chart(history.THIRD)
    spans = answer["spans"]["available_spans"]
    answer["spans"]["available_spans"] = [span for span in spans if span["query_value"] != "week"]
    history.register_listing(http, history.listing())
    history.register_history(http, history.OTHER, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_historical_portfolio(account_number=history.OTHER)

    assert_refused(raised_error, "the portfolio history", answer)


def test_a_history_without_lines_is_refused_for_its_shape_before_its_account(
    client: Client, http: HttpMock
):
    answer = edited(history.chart(history.THIRD), lines=REMOVED)
    history.register_listing(http, history.listing())
    history.register_history(http, history.OTHER, json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer holds no lines list; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_historical_portfolio(account_number=history.OTHER)


def test_a_history_naming_the_account_in_another_letter_case_reads(client: Client, http: HttpMock):
    history.register_listing(http, history.listing_renumbering(history.OTHER, LETTERED))
    history.register_history(http, LETTERED, json=history.chart(LETTERED_LOWER))

    series = client.get_historical_portfolio(account_number=LETTERED)

    assert series.account_number == LETTERED_LOWER
    assert history.sent(http) == [history.LISTING_REQUEST, history.history_request(LETTERED)]


# The portfolio, read on its own and by the account summary

PORTFOLIO_READS = [
    pytest.param("load_portfolio_profile", id="load_portfolio_profile"),
    pytest.param("build_account_summary", id="build_account_summary"),
]
# A portfolio's ``account`` that isn't the account read: another listed account, none, or a URL
# that names no account.
PORTFOLIO_NOT_THE_ACCOUNT_READ = [
    pytest.param(account_url(THIRD), id="another-account"),
    pytest.param(None, id="null"),
    pytest.param(REMOVED, id="absent"),
    pytest.param(f"{PORTFOLIOS}{SECOND}/", id="not-an-account-url"),
]


def portfolio_url(number: str) -> str:
    return f"{PORTFOLIOS}{number}/"


@pytest.mark.parametrize("method", PORTFOLIO_READS)
@pytest.mark.parametrize("echo", PORTFOLIO_NOT_THE_ACCOUNT_READ)
def test_a_portfolio_naming_another_account_raises_after_one_read(
    client: Client, http: HttpMock, method: str, echo: object
):
    record = edited(portfolio(SECOND), account=echo)
    answer_listing(http, accounts())
    http.get(portfolio_url(SECOND), json=record)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        getattr(client, method)(account_number=SECOND)

    assert_refused(raised_error, "the portfolio", record)
    assert sent(http) == [LISTING_REQUEST, get(portfolio_url(SECOND))]


@pytest.mark.parametrize("method", PORTFOLIO_READS)
def test_the_default_accounts_portfolio_naming_another_account_raises(
    client: Client, http: HttpMock, method: str
):
    record = portfolio(SECOND)
    answer_listing(http, accounts())
    http.get(portfolio_url(FIRST), json=record)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        getattr(client, method)()

    assert_refused(raised_error, "the portfolio", record)
    assert sent(http) == [LISTING_REQUEST, get(portfolio_url(FIRST))]


def test_a_portfolio_naming_the_account_in_another_letter_case_reads(
    client: Client, http: HttpMock
):
    record = portfolio(LETTERED_LOWER)
    answer_listing(http, lettered_listing())
    http.get(portfolio_url(LETTERED), json=record)

    result = client.load_portfolio_profile(account_number=LETTERED)

    assert result.raw == record
    assert sent(http) == [LISTING_REQUEST, get(portfolio_url(LETTERED))]


# The Raises entries


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize(
    "name",
    [
        "get_selected_tax_lots",
        "get_closed_tax_lots",
        "get_day_trades",
        "get_historical_portfolio",
        "load_portfolio_profile",
        "build_account_summary",
    ],
)
def test_each_reads_raises_names_unexpected_response_error(cls: type, name: str):
    assert UnexpectedResponseError in raised(getattr(cls, name))
