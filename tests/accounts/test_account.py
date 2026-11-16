"""What each account function sends, and what it makes of the reply, as they are today."""

from typing import Any

import pytest
import responses
from responses import matchers

import greenrobin_stocks as rh
from tests.conftest import API, INSTRUMENT_ID, INSTRUMENT_URL, QUOTE, SYMBOL

pytestmark = pytest.mark.unit


def test_get_margin_calls_for_a_symbol_sends_its_instrument_id(
    http: responses.RequestsMock, logged_in: None, stock_api: None
):
    margin_calls = [{"id": "CALL1", "state": "open"}]
    http.get(
        f"{API}/margin/calls/",
        match=[matchers.query_param_matcher({"equity_instrument_id": INSTRUMENT_ID})],
        json={"results": margin_calls},
    )

    assert rh.get_margin_calls(symbol=SYMBOL) == margin_calls


# A failed request raises these exceptions today; #6 changes how a failed request reports.


def test_get_total_dividends_raises_type_error_when_the_dividends_request_fails(
    http: responses.RequestsMock, logged_in: None
):
    http.get(f"{API}/dividends/", status=500)

    with pytest.raises(TypeError):
        rh.get_total_dividends()


# Every request build_holdings sends for one position in SYMBOL, and its reply.
HOLDINGS_REPLIES: dict[str, Any] = {
    f"{API}/positions/": {
        "results": [
            {
                "instrument": INSTRUMENT_URL,
                "quantity": "2",
                "average_buy_price": "100",
                "intraday_average_buy_price": "0",
            }
        ],
        "next": None,
    },
    f"{API}/portfolios/": {"results": [{"equity": "1000", "extended_hours_equity": None}]},
    f"{API}/accounts/": {"results": [{"cash": "100", "uncleared_deposits": "0"}]},
    INSTRUMENT_URL: {"symbol": SYMBOL, "type": "stock", "id": INSTRUMENT_ID},
    f"{API}/instruments/": {"results": [{"simple_name": "Apple"}]},
    f"{API}/quotes/": {"results": [QUOTE]},
    f"{API}/fundamentals/": {"results": [{"pe_ratio": "30"}]},
    f"{API}/dividends/": {"results": [], "next": None},
}
HOLDING_KEYS = [
    "price",
    "quantity",
    "average_buy_price",
    "equity",
    "percent_change",
    "intraday_percent_change",
    "equity_change",
    "type",
    "name",
    "id",
    "pe_ratio",
    "percentage",
]


def holdings_api(http: responses.RequestsMock, failing: str | None = None) -> None:
    """Register ``HOLDINGS_REPLIES``, with a server error for the ``failing`` URL."""
    for url, reply in HOLDINGS_REPLIES.items():
        if url == failing:
            http.get(url, status=500)
        else:
            http.get(url, json=reply)


@pytest.mark.parametrize(
    "failing", [INSTRUMENT_URL, f"{API}/quotes/"], ids=["instrument", "quotes"]
)
def test_build_holdings_skips_a_position_whose_request_fails(
    failing: str, http: responses.RequestsMock, logged_in: None
):
    holdings_api(http, failing)

    assert rh.build_holdings() == {}


def test_build_holdings_stops_a_holding_at_its_id_when_the_fundamentals_request_fails(
    http: responses.RequestsMock, logged_in: None
):
    holdings_api(http, f"{API}/fundamentals/")

    holdings = rh.build_holdings()

    assert list(holdings) == [SYMBOL]
    assert list(holdings[SYMBOL]) == HOLDING_KEYS[: HOLDING_KEYS.index("id") + 1]


def test_build_holdings_adds_no_dividend_figures_for_a_stock_without_dividends(
    http: responses.RequestsMock, logged_in: None
):
    holdings_api(http)

    holdings = rh.build_holdings(with_dividends=True)

    assert list(holdings[SYMBOL]) == HOLDING_KEYS
