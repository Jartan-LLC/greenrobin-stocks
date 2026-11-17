"""ST-004: one account's recent day trades, by the default rule or a given number.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent, in order.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DayTrade,
    DayTradeHistory,
    DefaultAccountError,
    RequestRefusedError,
)
from tests.accounts.records.lot_support import day_trades_url
from tests.accounts.records.support import (
    FIRST,
    LISTING_REQUEST,
    SECOND,
    THIRD,
    accounts,
    answer_listing,
    default_last,
    get,
    load,
    marked,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

REFUSED = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param("AB 12", ValueError, id="space"),
    pytest.param(12345, TypeError, id="int"),
]


def record(number: str = FIRST, **lists: list[dict[str, Any]]) -> dict[str, Any]:
    """The copied day-trade record, renumbered to ``number``, with ``lists`` set."""
    return {**load("day_trades"), "account_number": number, **lists}


# AC-004-1, AC-004-1b


@pytest.mark.parametrize(
    "listing",
    [pytest.param(accounts, id="default-first"), pytest.param(default_last, id="default-last")],
)
def test_the_default_accounts_day_trades_are_read_after_the_listing(
    client: Client, http: HttpMock, listing: Any
):
    answer_listing(http, listing())
    http.get(day_trades_url(FIRST), json=record())

    history = client.get_day_trades()

    assert isinstance(history, DayTradeHistory)
    assert history.account_number == FIRST
    assert history.equity_day_trades == []
    assert history.option_day_trades == []
    assert history.raw == record()
    assert sent(http) == [LISTING_REQUEST, get(day_trades_url(FIRST))]


# AC-004-1c


@pytest.mark.parametrize(
    "markers",
    [pytest.param((False, False, False), id="none"), pytest.param((True, True, False), id="two")],
)
def test_no_single_default_raises_and_sends_no_day_trade_request(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client.get_day_trades()

    assert sent(http) == [LISTING_REQUEST]


# AC-004-2, AC-004-2b


def test_a_given_number_is_read_with_one_request_and_no_listing(client: Client, http: HttpMock):
    http.get(day_trades_url(SECOND), json=record(SECOND))

    history = client.get_day_trades(account_number=SECOND)

    assert history.account_number == SECOND
    assert sent(http) == [get(day_trades_url(SECOND))]


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client.get_day_trades(account_number=value)

    assert http.calls == []


def test_a_404_raises_the_request_paths_exception(client: Client, http: HttpMock):
    http.get(day_trades_url(THIRD), status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as excinfo:
        client.get_day_trades(account_number=THIRD)

    assert excinfo.value.status == 404
    assert sent(http) == [get(day_trades_url(THIRD))]


# AC-004-3


def test_day_trades_read_as_models_in_order(client: Client, http: HttpMock):
    equity = [{"symbol": "ABCD", "side": "buy"}, {"symbol": "EFGH", "side": "sell"}]
    option = [{"chain_symbol": "ABCD", "quantity": "1.0000"}]
    http.get(
        day_trades_url(SECOND),
        json=record(SECOND, equity_day_trades=equity, option_day_trades=option),
    )

    history = client.get_day_trades(account_number=SECOND)

    assert history.equity_day_trades is not None
    assert history.option_day_trades is not None
    assert len(history.equity_day_trades) == 2
    assert all(isinstance(trade, DayTrade) for trade in history.equity_day_trades)
    assert [trade.raw for trade in history.equity_day_trades] == equity
    assert [trade.raw for trade in history.option_day_trades] == option
