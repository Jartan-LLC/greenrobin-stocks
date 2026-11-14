"""Stock lookups: quotes and pricebooks by symbol, and historicals."""

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API, INSTRUMENT_ID, SYMBOL

pytestmark = pytest.mark.unit

QUOTE_REPLY = {"symbol": SYMBOL, "ask_price": "150.120000", "bid_price": "149.880000"}
PRICEBOOK_REPLY = {
    "asks": [{"price": {"amount": "150.12"}, "quantity": 100}],
    "bids": [{"price": {"amount": "149.88"}, "quantity": 200}],
}


def test_stock_quote_by_symbol_filters_the_reply_by_info(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/marketdata/quotes/{INSTRUMENT_ID}/", json=QUOTE_REPLY)

    assert rh.get_stock_quote_by_symbol("aapl", info="ask_price") == "150.120000"


def test_pricebook_by_symbol_filters_the_reply_by_info(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/marketdata/pricebook/snapshots/{INSTRUMENT_ID}/", json=PRICEBOOK_REPLY)

    assert rh.get_pricebook_by_symbol("aapl", info="bids") == PRICEBOOK_REPLY["bids"]


def test_stock_historicals_raises_type_error_on_a_null_ticker_in_the_reply(
    http: responses.RequestsMock,
):
    # A failed request's TypeError today; #6 changes how a failed request reports.
    http.get(
        f"{API}/quotes/historicals/",
        json={"results": [{"symbol": SYMBOL, "historicals": [{"close_price": "1"}]}, None]},
    )

    with pytest.raises(TypeError):
        rh.get_stock_historicals([SYMBOL, "MSFT"])
