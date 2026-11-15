"""What each account function sends, and what it makes of the reply, as they are today."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import responses
from responses import matchers

import greenrobin_stocks as rh
from tests.conftest import API, INSTRUMENT_ID, INSTRUMENT_URL, QUOTE, SYMBOL, UUID, posts

pytestmark = pytest.mark.unit

RELATIONSHIP_URL = f"{API}/ach/relationships/REL1/"
TRANSFER_REPLY = {"id": "TRANSFER1", "state": "pending"}


@pytest.mark.parametrize(
    ("call", "direction"),
    [
        (rh.withdrawl_funds_to_bank_account, "withdraw"),
        (rh.deposit_funds_to_robinhood_account, "deposit"),
    ],
    ids=["withdrawl_funds_to_bank_account", "deposit_funds_to_robinhood_account"],
)
def test_transfer_posts_a_form_body(
    call: Callable[..., Any], direction: str, http: responses.RequestsMock, logged_in: None
):
    http.post(f"{API}/ach/transfers/", json=TRANSFER_REPLY)

    result = call(RELATIONSHIP_URL, 100)

    assert result == TRANSFER_REPLY
    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", f"{API}/ach/transfers/")
    assert UUID.match(body.pop("ref_id"))
    assert body == {"amount": "100", "direction": direction, "ach_relationship": RELATIONSHIP_URL}


def test_transfer_filters_the_reply_by_info(http: responses.RequestsMock, logged_in: None):
    http.post(f"{API}/ach/transfers/", json=TRANSFER_REPLY)

    assert rh.deposit_funds_to_robinhood_account(RELATIONSHIP_URL, 100, info="state") == "pending"


def test_unlink_bank_account_posts_an_empty_body(http: responses.RequestsMock, logged_in: None):
    url = f"{API}/ach/relationships/REL1/unlink/"
    http.post(url, json={})

    result = rh.unlink_bank_account("REL1")

    assert result == {}
    assert posts(http) == [("POST", url, None)]


@pytest.mark.parametrize(
    ("call", "operation"),
    [
        (rh.post_symbols_to_watchlist, "create"),
        (rh.delete_symbols_from_watchlist, "delete"),
    ],
    ids=["post_symbols_to_watchlist", "delete_symbols_from_watchlist"],
)
def test_watchlist_change_posts_one_item_per_symbol(
    call: Callable[..., Any],
    operation: str,
    http: responses.RequestsMock,
    logged_in: None,
    stock_api: None,
):
    http.get(
        f"{API}/midlands/lists/default/",
        json={
            "results": [
                {"display_name": "Other", "id": "LIST0"},
                {"display_name": "Tech", "id": "LIST1"},
            ]
        },
    )
    http.post(f"{API}/midlands/lists/items/", json={"ok": True})

    result = call(["aapl", " AAPL "], name="Tech")

    assert result == [{"ok": True}]
    assert posts(http) == [
        (
            "POST",
            f"{API}/midlands/lists/items/",
            {
                "LIST1": [
                    {
                        "object_type": "instrument",
                        "object_id": INSTRUMENT_ID,
                        "operation": operation,
                    }
                ]
            },
        )
    ]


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


def test_download_document_raises_attribute_error_when_the_download_fails(
    http: responses.RequestsMock, logged_in: None, tmp_path: Path
):
    url = f"{API}/documents/DOC1/download/"
    http.get(url, status=500)

    with pytest.raises(AttributeError):
        rh.download_document(url, name="statement", dirpath=f"{tmp_path}/")


@pytest.mark.parametrize(
    "call",
    [
        lambda: rh.get_watchlist_by_name("Tech"),
        lambda: rh.post_symbols_to_watchlist(SYMBOL, name="Tech"),
        lambda: rh.delete_symbols_from_watchlist(SYMBOL, name="Tech"),
    ],
    ids=["get_watchlist_by_name", "post_symbols_to_watchlist", "delete_symbols_from_watchlist"],
)
def test_watchlist_functions_raise_type_error_when_the_watchlists_request_fails(
    call: Callable[[], Any], http: responses.RequestsMock, logged_in: None, stock_api: None
):
    http.get(f"{API}/midlands/lists/default/", status=500)

    with pytest.raises(TypeError):
        call()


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
