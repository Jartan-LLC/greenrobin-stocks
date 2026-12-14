"""Quote payloads and builders shared by the quote and price-pick tests."""

from typing import Any

from tests.market_data.lookups.fixtures import AAPL_ID, MSFT_ID, MSFT_URL, load

# Robinhood's report when every symbol sent is inactive, with synthetic ids.
INACTIVE: dict[str, Any] = {"inactive_instruments": [AAPL_ID, MSFT_ID]}


def quote(stock: str = "AAPL", /, **fields: Any) -> dict[str, Any]:
    """The committed AAPL quote, or a synthetic variant of it for MSFT, with ``fields`` set."""
    record: dict[str, Any] = load("get_stock_quote_by_id")
    if stock == "MSFT":
        record.update(symbol="MSFT", instrument=MSFT_URL, instrument_id=MSFT_ID)
    record.update(fields)
    return record


def quotes(*records: dict[str, Any] | None) -> dict[str, Any]:
    """A ``quotes/?symbols=`` answer in the captured shape."""
    return {"results": list(records)}


SESSION_PRICES = {
    "last_non_reg_trade_price": "123.450000",
    "venue_last_non_reg_trade_time": "2026-01-03T01:00:00Z",
    "venue_last_trade_time": "2026-01-02T20:59:59Z",
    "last_extended_hours_trade_price": "122.100000",
    "last_trade_price": "121.000000",
    "ask_price": "122.600000",
    "bid_price": "122.500000",
}


NONE_OF_THE_TRADES = {
    "last_non_reg_trade_price": None,
    "last_extended_hours_trade_price": None,
    "last_trade_price": None,
}
