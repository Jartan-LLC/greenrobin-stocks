"""ST-003: the portfolio profile of the default account, or of the account asked for.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    Portfolio,
    RequestRefusedError,
    UnreadableFieldError,
)
from tests.accounts.selection.support import (
    DEFAULT,
    LISTING_REQUEST,
    PORTFOLIOS,
    SECOND,
    THIRD,
    URLS,
    answer_listing,
    default_last,
    marked,
    portfolio,
    portfolio_request,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

PORTFOLIO_NUMBER_FIELDS = (
    "market_value",
    "equity",
    "extended_hours_market_value",
    "extended_hours_equity",
    "extended_hours_portfolio_equity",
    "last_core_market_value",
    "last_core_equity",
    "last_core_portfolio_equity",
    "excess_margin",
    "excess_maintenance",
    "excess_margin_with_uncleared_deposits",
    "excess_maintenance_with_uncleared_deposits",
    "intraday_excess_maintenance",
    "equity_previous_close",
    "portfolio_equity_previous_close",
    "adjusted_equity_previous_close",
    "adjusted_portfolio_equity_previous_close",
    "withdrawable_amount",
    "unwithdrawable_deposits",
    "unwithdrawable_grants",
    "non_usd_currency_equity",
)
NULL_IN_FIXTURE = (
    "extended_hours_market_value",
    "extended_hours_equity",
    "extended_hours_portfolio_equity",
    "excess_margin",
    "excess_maintenance",
    "excess_margin_with_uncleared_deposits",
    "excess_maintenance_with_uncleared_deposits",
    "intraday_excess_maintenance",
)


def answer_portfolio(http: HttpMock, number: str, **reply: Any) -> None:
    http.get(f"{PORTFOLIOS}{number}/", **reply)


# AC-003-1, AC-003-1b: the default's portfolio, after the listing


def test_the_default_listed_last_gets_its_portfolio_after_the_listing(
    client: Client, http: HttpMock
):
    answer_listing(http, default_last())
    answer_portfolio(http, DEFAULT, json=portfolio())

    result = client.load_portfolio_profile()

    assert isinstance(result, Portfolio)
    assert sent(http) == [LISTING_REQUEST, portfolio_request(DEFAULT)]


@pytest.mark.parametrize(
    ("listed", "count_marked"),
    [
        pytest.param(marked(False, False, False), 0, id="none"),
        pytest.param(marked(True, True, False), 2, id="two"),
    ],
)
def test_an_undeterminable_default_raises_and_sends_no_portfolio_request(
    client: Client, http: HttpMock, listed: list[dict[str, Any]], count_marked: int
):
    answer_listing(http, listed)

    with pytest.raises(DefaultAccountError) as raised:
        client.load_portfolio_profile()

    assert (raised.value.listed, raised.value.marked) == (3, count_marked)
    assert sent(http) == [LISTING_REQUEST]


# AC-003-2, AC-003-2b: the model's kinds


def test_the_portfolio_reads_its_fields_with_their_kinds(client: Client, http: HttpMock):
    record = portfolio()
    answer_listing(http, default_last())
    answer_portfolio(http, DEFAULT, json=portfolio())

    result = client.load_portfolio_profile()

    for name in PORTFOLIO_NUMBER_FIELDS:
        expected = None if record[name] is None else Decimal(record[name])
        assert getattr(result, name) == expected, name
    for name in NULL_IN_FIXTURE:
        assert getattr(result, name) is None, name
    assert result.equity == Decimal("122.5555")
    assert result.withdrawable_amount == Decimal("122.55")
    assert result.start_date == datetime.date(2026, 1, 2)
    assert result.account == URLS[0]
    assert result.url == f"{PORTFOLIOS}{DEFAULT}/"
    assert result.is_primary_account is True
    assert result.raw == record


def test_an_unconvertible_amount_raises_naming_portfolio_and_the_field(
    client: Client, http: HttpMock
):
    answer_listing(http, default_last())
    answer_portfolio(http, DEFAULT, json={**portfolio(), "equity": "abc"})

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_portfolio_profile()

    assert str(raised.value) == "Portfolio.equity: expected a decimal number"


# AC-003-3, AC-003-3b: the account asked for


def test_a_given_number_reads_that_portfolio_alone(client: Client, http: HttpMock):
    record = {**portfolio(), "account": URLS[1], "url": f"{PORTFOLIOS}{SECOND}/"}
    answer_portfolio(http, SECOND, json=record)

    result = client.load_portfolio_profile(account_number=SECOND)

    assert result.account == URLS[1]
    assert sent(http) == [portfolio_request(SECOND)]


def test_a_number_robinhood_answers_404_for_raises_its_status(client: Client, http: HttpMock):
    answer_portfolio(http, THIRD, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.load_portfolio_profile(account_number=THIRD)

    assert raised.value.status == 404
    assert sent(http) == [portfolio_request(THIRD)]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param("AB 12", ValueError, id="space"),
        pytest.param("AB12?x=1", ValueError, id="query"),
        pytest.param(12345, TypeError, id="int"),
    ],
)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client.load_portfolio_profile(account_number=value)

    assert http.calls == []
