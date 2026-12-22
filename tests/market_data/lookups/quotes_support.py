"""Quote payloads, builders and select_price's cases, shared by the quote and price-pick tests."""

from typing import Any

import pytest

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


# select_price's rule: the quote fields set over SESSION_PRICES, the options, and the price it
# picks.
PICKS = [
    pytest.param({}, {}, "123.450000", id="non-regular-later"),
    pytest.param(
        {"venue_last_non_reg_trade_time": "2026-01-02T16:00:00-05:00"},
        {},
        "123.450000",
        id="non-regular-later-other-offset",
    ),
    pytest.param(
        {"last_trade_price": None, "venue_last_non_reg_trade_time": None},
        {},
        "123.450000",
        id="non-regular-no-last-trade",
    ),
    pytest.param(
        {"venue_last_non_reg_trade_time": "2026-01-02T15:59:58-05:00"},
        {},
        "121.000000",
        id="non-regular-earlier-other-offset",
    ),
    pytest.param(
        {"venue_last_non_reg_trade_time": "2026-01-02T20:59:59Z"},
        {},
        "121.000000",
        id="non-regular-same-time",
    ),
    pytest.param(
        {"venue_last_non_reg_trade_time": None}, {}, "121.000000", id="non-regular-no-time"
    ),
    pytest.param({"venue_last_trade_time": None}, {}, "121.000000", id="regular-no-time"),
    pytest.param(
        {
            "venue_last_non_reg_trade_time": "2026-01-02T09:00:00Z",
            "last_extended_hours_trade_price": None,
        },
        {},
        "121.000000",
        id="non-regular-earlier-no-extended",
    ),
    pytest.param(
        {"last_non_reg_trade_price": None}, {}, "121.000000", id="last-over-untimed-extended"
    ),
    pytest.param(
        {"last_non_reg_trade_price": "", "last_extended_hours_trade_price": None},
        {},
        "121.000000",
        id="last",
    ),
    pytest.param({}, {"include_extended_hours": False}, "121.000000", id="regular-hours"),
    pytest.param(NONE_OF_THE_TRADES, {"price_type": "ask_price"}, "122.600000", id="ask"),
    pytest.param(
        NONE_OF_THE_TRADES,
        {"price_type": "bid_price", "include_extended_hours": False},
        "122.500000",
        id="bid",
    ),
]

# The quotes select_price raises for: the fields set over SESSION_PRICES, the options, and the
# field it names.
MISSING_FIELDS = [
    pytest.param(NONE_OF_THE_TRADES, {}, "last_trade_price", id="no-trade"),
    pytest.param(
        {"last_trade_price": None},
        {"include_extended_hours": False},
        "last_trade_price",
        id="no-last-trade",
    ),
    pytest.param({"ask_price": None}, {"price_type": "ask_price"}, "ask_price", id="no-ask"),
    pytest.param({"bid_price": ""}, {"price_type": "bid_price"}, "bid_price", id="no-bid"),
]

# get_latest_price's rule with its defaults, as the lookups and the holdings apply it: the five
# trade fields of a quote, and the price picked. last_extended_hours_trade_price carries no time.
LATEST_PRICE_RULE = [
    pytest.param(
        {
            "last_trade_price": "121.00",
            "venue_last_trade_time": "2026-01-02T20:59:59Z",
            "last_non_reg_trade_price": "119.00",
            "venue_last_non_reg_trade_time": "2026-01-02T09:00:00Z",
            "last_extended_hours_trade_price": "118.00",
        },
        "121.00",
        id="earlier-non-regular-and-untimed-beside-a-later-last-trade",
    ),
    pytest.param(
        {
            "last_trade_price": "121.00",
            "venue_last_trade_time": "2026-01-02T20:59:59Z",
            "last_non_reg_trade_price": None,
            "venue_last_non_reg_trade_time": None,
            "last_extended_hours_trade_price": "118.00",
        },
        "121.00",
        id="last-trade-over-untimed",
    ),
    pytest.param(
        {
            "last_trade_price": None,
            "venue_last_trade_time": None,
            "last_non_reg_trade_price": None,
            "venue_last_non_reg_trade_time": None,
            "last_extended_hours_trade_price": "118.00",
        },
        "118.00",
        id="only-untimed",
    ),
    pytest.param(
        {
            "last_trade_price": "121.00",
            "venue_last_trade_time": "2026-01-02T20:59:59Z",
            "last_non_reg_trade_price": "123.45",
            "venue_last_non_reg_trade_time": "2026-01-03T01:00:00Z",
            "last_extended_hours_trade_price": "118.00",
        },
        "123.45",
        id="later-timed-non-regular",
    ),
    pytest.param(
        {
            "last_trade_price": "121.00",
            "venue_last_trade_time": "2026-01-02T20:59:59Z",
            "last_non_reg_trade_price": "120.50",
            "venue_last_non_reg_trade_time": "2026-01-02T13:00:00Z",
            "last_extended_hours_trade_price": "119.75",
        },
        "121.00",
        id="earlier-timed-non-regular-with-untimed",
    ),
    pytest.param(
        {
            "last_trade_price": None,
            "venue_last_trade_time": None,
            "last_non_reg_trade_price": "120.00",
            "venue_last_non_reg_trade_time": None,
            "last_extended_hours_trade_price": "118.00",
        },
        "120.00",
        id="no-last-trade-untimed-non-regular-and-untimed",
    ),
]
