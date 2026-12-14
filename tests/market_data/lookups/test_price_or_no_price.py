"""The non-raising price pick: ``select_price``'s rule, with a ``NoPrice`` where it raises.

Each case takes a row of ``select_price``'s tables in ``test_quote_operations.py`` and
compares the pick with what ``select_price`` does on the same quote, run here, so the
expectation is ``select_price``'s own.
"""

from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import IncompleteResponseError, NoPrice, StockQuote, _market_data
from greenrobin_stocks._market_data import _company, _lookups, _markets, select_price
from greenrobin_stocks._market_data._lookups import quotes
from greenrobin_stocks._market_data._shared import PriceField
from greenrobin_stocks._models.base import build
from tests.market_data.lookups.test_quote_operations import NONE_OF_THE_TRADES
from tests.market_data.lookups.test_quotes import SESSION_PRICES, quote

pytestmark = pytest.mark.unit


def session_quote(fields: dict[str, Any]) -> StockQuote:
    return build(StockQuote, quote(**{**SESSION_PRICES, **fields}))


# The rows of test_select_price_picks_by_the_rule, with the same ids.
@pytest.mark.parametrize(
    ("fields", "options"),
    [
        ({}, {}),
        ({"venue_last_non_reg_trade_time": "2026-01-02T16:00:00-05:00"}, {}),
        ({"last_trade_price": None, "venue_last_non_reg_trade_time": None}, {}),
        ({"venue_last_non_reg_trade_time": "2026-01-02T15:59:58-05:00"}, {}),
        ({"venue_last_non_reg_trade_time": "2026-01-02T20:59:59Z"}, {}),
        ({"venue_last_non_reg_trade_time": None}, {}),
        ({"venue_last_trade_time": None}, {}),
        (
            {
                "venue_last_non_reg_trade_time": "2026-01-02T09:00:00Z",
                "last_extended_hours_trade_price": None,
            },
            {},
        ),
        ({"last_non_reg_trade_price": None}, {}),
        ({"last_non_reg_trade_price": "", "last_extended_hours_trade_price": None}, {}),
        ({}, {"include_extended_hours": False}),
        (NONE_OF_THE_TRADES, {"price_type": "ask_price"}),
        (NONE_OF_THE_TRADES, {"price_type": "bid_price", "include_extended_hours": False}),
    ],
    ids=[
        "non-regular-later",
        "non-regular-later-other-offset",
        "non-regular-no-last-trade",
        "non-regular-earlier-other-offset",
        "non-regular-same-time",
        "non-regular-no-time",
        "regular-no-time",
        "non-regular-earlier-no-extended",
        "extended",
        "last",
        "regular-hours",
        "ask",
        "bid",
    ],
)
def test_the_pick_gives_the_price_select_price_gives(
    fields: dict[str, Any], options: dict[str, Any]
):
    record = session_quote(fields)

    assert quotes.price_or_no_price(record, **options) == select_price(record, **options)


# The rows of test_select_price_raises_naming_the_missing_field, with the same ids.
@pytest.mark.parametrize(
    ("fields", "options", "field"),
    [
        (NONE_OF_THE_TRADES, {}, "last_trade_price"),
        ({"last_trade_price": None}, {"include_extended_hours": False}, "last_trade_price"),
        ({"ask_price": None}, {"price_type": "ask_price"}, "ask_price"),
        ({"bid_price": ""}, {"price_type": "bid_price"}, "bid_price"),
    ],
    ids=["no-trade", "no-last-trade", "no-ask", "no-bid"],
)
def test_the_pick_names_the_field_select_price_raises_for(
    fields: dict[str, Any], options: dict[str, Any], field: PriceField
):
    record = session_quote(fields)
    with pytest.raises(IncompleteResponseError) as raised:
        select_price(record, **options)
    assert raised.value.field == field

    assert quotes.price_or_no_price(record, **options) == NoPrice("AAPL", field)


@pytest.mark.parametrize("price_type", ["last_price", "", 5])
def test_the_pick_refuses_a_bad_price_type_as_select_price_does(price_type: object):
    record = build(StockQuote, quote())

    with pytest.raises(ValueError, match=r"^price_type must be 'ask_price', 'bid_price' or None$"):
        quotes.price_or_no_price(record, price_type=price_type)  # pyright: ignore[reportArgumentType] -- refused input


def test_a_quote_without_a_symbol_or_a_trade_gives_a_no_price_naming_no_symbol():
    record = build(StockQuote, quote(**{**NONE_OF_THE_TRADES, "symbol": None}))

    assert quotes.price_or_no_price(record) == NoPrice("", "last_trade_price")


def test_the_pick_is_one_object_on_every_path_and_never_exported():
    assert _lookups.price_or_no_price is quotes.price_or_no_price
    assert _market_data.price_or_no_price is quotes.price_or_no_price
    for namespace in (_market_data, _lookups, _company, _markets, greenrobin_stocks):
        assert "price_or_no_price" not in namespace.__all__
