"""The summary of one account, resolved once.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent, in order.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    AccountSummary,
    Client,
    DefaultAccountError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.records.support import (
    ACCOUNTS,
    DIVIDENDS,
    FIRST,
    LISTING_QUERY,
    LISTING_REQUEST,
    PORTFOLIOS,
    SECOND,
    account,
    account_url,
    accounts,
    answer_listing,
    answer_pages,
    default_last,
    dividends_request,
    get,
    lettered,
    marked,
    portfolio,
    sent,
    two_account_dividends,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, edited

pytestmark = pytest.mark.unit


def answer_portfolio(http: HttpMock, number: str, **reply: Any) -> None:
    http.get(f"{PORTFOLIOS}{number}/", **reply)


def portfolio_request(number: str) -> tuple[str, str, dict[str, str]]:
    return get(f"{PORTFOLIOS}{number}/")


def answer_dividends(http: HttpMock, number: str, entries: list[dict[str, Any]]) -> None:
    answer_pages(http, DIVIDENDS, entries, account_numbers=number)


def firsts() -> list[dict[str, Any]]:
    """``FIRST``'s two dividends of ``two_account_dividends``, which total ``0.11``."""
    return two_account_dividends()[:2]


NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend names no account, or "
    "an account not asked for"
)


# The default, listed last


def test_the_default_listed_last_is_summarized_from_its_own_figures(client: Client, http: HttpMock):
    record = {**portfolio(FIRST), "equity": "122.5555", "extended_hours_equity": "121.25"}
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=record)
    answer_dividends(http, FIRST, firsts())

    summary = client.build_account_summary()

    assert isinstance(summary, AccountSummary)
    assert sent(http) == [LISTING_REQUEST, portfolio_request(FIRST), dividends_request(FIRST)]
    assert summary.equity == Decimal("122.5555")
    assert summary.extended_hours_equity == Decimal("121.25")
    assert summary.cash == Decimal(account(FIRST)["portfolio_cash"])
    assert summary.dividend_total == Decimal("0.11")


def test_another_accounts_unreadable_listing_entry_doesnt_stop_the_summary(
    client: Client, http: HttpMock
):
    listed = default_last()
    edited(listed[0], cash="abc")
    answer_listing(http, listed)
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, firsts())

    summary = client.build_account_summary()

    assert summary.dividend_total == Decimal("0.11")
    assert sent(http) == [LISTING_REQUEST, portfolio_request(FIRST), dividends_request(FIRST)]


@pytest.mark.parametrize("fields", [{}, {"amount": "abc"}], ids=["readable", "unreadable"])
def test_a_dividend_of_another_account_raises_in_the_summary(
    client: Client, http: HttpMock, fields: dict[str, str]
):
    first, second, third = two_account_dividends()
    stray = edited(third, **fields)
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, [first, stray, second])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_account_summary()

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == stray


def test_a_dividend_spelling_the_number_in_another_letter_case_counts_in_the_summary(
    client: Client, http: HttpMock
):
    own = edited(firsts()[0], account=account_url(LETTERED_LOWER))
    answer_listing(http, lettered())
    answer_portfolio(http, LETTERED, json=portfolio(LETTERED))
    answer_dividends(http, LETTERED, [own])

    summary = client.build_account_summary(account_number=LETTERED)

    assert summary.dividend_total == Decimal("0.05")
    assert sent(http) == [
        LISTING_REQUEST,
        portfolio_request(LETTERED),
        dividends_request(LETTERED),
    ]


def test_a_dividend_of_the_account_listed_in_the_other_letter_case_raises_in_the_summary(
    client: Client, http: HttpMock
):
    first, second, third = lettered()
    stray = edited(firsts()[0], account=account_url(LETTERED_LOWER))
    answer_listing(http, [first, second, edited(third, account_number=LETTERED_LOWER)])
    answer_portfolio(http, LETTERED, json=portfolio(LETTERED))
    answer_dividends(http, LETTERED, [stray])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_account_summary(account_number=LETTERED)

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == stray


def test_the_accounts_own_unreadable_dividend_raises(client: Client, http: HttpMock):
    first, second = firsts()
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, [first, edited(second, paid_at="yesterday")])

    with pytest.raises(UnreadableFieldError) as raised:
        client.build_account_summary()

    assert str(raised.value) == (
        f"Dividend.paid_at: expected a timestamp with a time zone; {ANSWER_CLAUSE}"
    )


def test_an_unattributable_dividend_raises_in_the_summary(client: Client, http: HttpMock):
    first, second = firsts()
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    stray = edited(two_account_dividends()[2], account=None)
    answer_dividends(http, FIRST, [first, second, stray])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_account_summary()

    assert str(raised.value) == (
        "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend's account isn't "
        f"an account URL; {ANSWER_CLAUSE}"
    )
    assert raised.value.body == stray


def test_the_cash_is_unrounded_and_every_figure_a_decimal(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, firsts())

    summary = client.build_account_summary()

    assert account(FIRST)["portfolio_cash"] == "122.5555"
    assert str(summary.cash) == "122.5555"
    assert type(summary.equity) is Decimal
    assert summary.equity == Decimal(portfolio(FIRST)["equity"])
    assert type(summary.dividend_total) is Decimal
    assert portfolio(FIRST)["extended_hours_equity"] is None
    assert summary.extended_hours_equity is None


def test_the_raw_holds_the_figures_as_written(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, firsts())

    summary = client.build_account_summary()

    assert summary.raw == {
        "equity": portfolio(FIRST)["equity"],
        "extended_hours_equity": None,
        "cash": "122.5555",
        "dividend_total": "0.11",
    }


# The account asked for


def test_a_given_number_is_summarized_from_its_listing_entry_portfolio_and_dividends(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_portfolio(http, SECOND, json={**portfolio(SECOND), "equity": "7.25"})
    answer_dividends(http, SECOND, two_account_dividends()[2:])

    summary = client.build_account_summary(account_number=SECOND)

    assert sent(http) == [
        LISTING_REQUEST,
        portfolio_request(SECOND),
        dividends_request(SECOND),
    ]
    assert summary.equity == Decimal("7.25")
    assert summary.cash == Decimal(account(SECOND)["portfolio_cash"])
    assert summary.dividend_total == Decimal("0.06")


@pytest.mark.parametrize("given", [False, True], ids=["default", "given"])
def test_an_account_without_a_url_is_summarized(client: Client, http: HttpMock, given: bool):
    first, *rest = accounts()
    without_url = edited(first, url=None)
    answer_listing(http, [*rest, without_url])
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    answer_dividends(http, FIRST, firsts())

    summary = client.build_account_summary(account_number=FIRST if given else None)

    assert sent(http) == [
        LISTING_REQUEST,
        portfolio_request(FIRST),
        dividends_request(FIRST),
    ]
    assert summary.cash == Decimal("122.5555")


# Failures raise, with no summary


@pytest.mark.parametrize(
    "listed",
    [
        pytest.param(marked(False, False, False), id="none"),
        pytest.param(marked(True, True, False), id="two"),
    ],
)
def test_an_undeterminable_default_raises_with_no_portfolio_or_dividend_request(
    client: Client, http: HttpMock, listed: list[dict[str, Any]]
):
    answer_listing(http, listed)

    with pytest.raises(DefaultAccountError):
        client.build_account_summary()

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param(12345, TypeError, id="int"),
    ],
)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client.build_account_summary(account_number=value)

    assert http.calls == []


def test_an_unlisted_number_raises_value_error_with_no_portfolio_or_dividend_request(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"^account_number isn't one of the accounts") as raised:
        client.build_account_summary(account_number="900000009")

    assert "900000009" not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


def test_a_failed_listing_request_raises_with_nothing_after(client: Client, http: HttpMock):
    http.get(ACCOUNTS, query=LISTING_QUERY, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.build_account_summary(account_number=SECOND)

    assert sent(http) == [LISTING_REQUEST]


def test_a_failed_portfolio_request_raises_with_no_dividend_request(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.build_account_summary()

    assert sent(http) == [LISTING_REQUEST, portfolio_request(FIRST)]


def test_a_failed_dividend_request_raises(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_portfolio(http, FIRST, json=portfolio(FIRST))
    http.get(DIVIDENDS, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.build_account_summary()

    assert sent(http) == [LISTING_REQUEST, portfolio_request(FIRST), dividends_request(FIRST)]
