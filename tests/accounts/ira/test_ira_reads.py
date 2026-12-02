"""An IRA's account, portfolio, positions and day trades, read by its number.

Each read runs on a synthetic fixture whose fields are the ones a read-only capture of both
IRAs recorded. Every case runs on ``Client`` and ``AsyncClient`` through the harness, for
the Roth and the traditional IRA, and asserts the exact requests sent.
"""

from typing import Any

import pytest

from greenrobin_stocks import Account, Client, DayTradeHistory, Portfolio, StockPosition
from greenrobin_stocks._models.base import declared_fields
from tests.accounts.ira.support import (
    ACCOUNTS,
    IRA_TYPES,
    LISTING_REQUEST,
    PORTFOLIOS,
    POSITIONS,
    ROTH,
    TRADITIONAL,
    answer_listing,
    entries,
    ira_reply,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

IRAS = [pytest.param(ROTH, id="roth"), pytest.param(TRADITIONAL, id="traditional")]
OPEN = {"nonzero": "true"}
NO_QUERY: dict[str, str] = {}
# (method, fixture, the query every request carries besides the number)
POSITION_READS = [
    pytest.param(("get_all_positions", "positions", NO_QUERY), id="all"),
    pytest.param(("get_open_stock_positions", "open_positions", OPEN), id="open"),
]
PositionRead = tuple[str, str, dict[str, str]]


def listed_with(number: str, record: dict[str, Any]) -> list[dict[str, Any]]:
    """The typed listing, the entry of the account numbered ``number`` replaced by ``record``."""
    return [record if entry["account_number"] == number else entry for entry in entries()]


@pytest.mark.parametrize("number", IRAS)
def test_an_iras_account_profile_is_built_from_the_listing_with_one_get(
    client: Client, http: HttpMock, number: str
):
    record = ira_reply("account", number)
    answer_listing(http, listed_with(number, record))

    account = client.load_account_profile(account_number=number)

    assert isinstance(account, Account)
    assert account.account_number == number
    assert account.brokerage_account_type == IRA_TYPES[number]
    assert account.is_ira is True
    # The reply holds fields Account doesn't declare; .raw keeps them with the rest.
    assert set(record).difference(declared_fields(Account))
    assert account.raw == record
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("number", IRAS)
def test_an_iras_portfolio_is_read_after_the_listing(client: Client, http: HttpMock, number: str):
    record = ira_reply("portfolio", number)
    answer_listing(http, entries())
    http.get(f"{PORTFOLIOS}{number}/", json=record)

    portfolio = client.load_portfolio_profile(account_number=number)

    assert isinstance(portfolio, Portfolio)
    assert portfolio.url == f"{PORTFOLIOS}{number}/"
    assert portfolio.account == f"{ACCOUNTS}{number}/"
    assert portfolio.raw == record
    assert sent(http) == [LISTING_REQUEST, ("GET", f"{PORTFOLIOS}{number}/", {})]


@pytest.mark.parametrize("read", POSITION_READS)
@pytest.mark.parametrize("number", IRAS)
def test_an_iras_positions_are_read_by_its_number_after_the_listing_in_order(
    client: Client, http: HttpMock, number: str, read: PositionRead
):
    method, fixture, query = read
    reply = ira_reply(fixture, number)
    answer_listing(http, entries())
    http.get(POSITIONS, query={**query, "account_number": number}, json=reply)

    positions = getattr(client, method)(account_number=number)

    assert len(reply["results"]) >= 2
    assert all(isinstance(position, StockPosition) for position in positions)
    assert [position.raw for position in positions] == reply["results"]
    assert {position.account_number for position in positions} == {number}
    assert sent(http) == [LISTING_REQUEST, ("GET", POSITIONS, {**query, "account_number": number})]


@pytest.mark.parametrize("number", IRAS)
def test_an_iras_day_trades_are_read_after_the_listing(client: Client, http: HttpMock, number: str):
    record = ira_reply("day_trades", number)
    url = f"{ACCOUNTS}{number}/recent_day_trades/"
    answer_listing(http, entries())
    http.get(url, json=record)

    history = client.get_day_trades(account_number=number)

    assert isinstance(history, DayTradeHistory)
    assert history.account_number == number
    assert history.equity_day_trades == []
    assert history.option_day_trades == []
    assert history.raw == record
    assert sent(http) == [LISTING_REQUEST, ("GET", url, {})]
