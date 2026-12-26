"""The non-raising price pick: ``select_price``'s rule, with a ``NoPrice`` where it raises.

Each case takes a row of the tables ``select_price``'s own tests run on, in
``quotes_support.py``: the pick gives the price those tests expect, and a ``NoPrice`` naming the
field where they expect ``select_price`` to raise.
"""

import re
from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import NoPrice, StockQuote, _market_data
from greenrobin_stocks._market_data import _company, _lookups, _markets
from greenrobin_stocks._market_data._lookups import quotes
from greenrobin_stocks._market_data._shared import PriceField
from greenrobin_stocks._models.base import build
from tests.market_data.lookups.quotes_support import (
    MISSING_FIELDS,
    NONE_OF_THE_TRADES,
    PICKS,
    SESSION_PRICES,
    quote,
)

pytestmark = pytest.mark.unit


def session_quote(fields: dict[str, Any]) -> StockQuote:
    return build(StockQuote, quote(**{**SESSION_PRICES, **fields}))


@pytest.mark.parametrize(("fields", "options", "expected"), PICKS)
def test_the_pick_gives_the_price_select_price_gives(
    fields: dict[str, Any], options: dict[str, Any], expected: str
):
    record = session_quote(fields)

    assert quotes.price_or_no_price(record, **options) == Decimal(expected)


@pytest.mark.parametrize(("fields", "options", "field"), MISSING_FIELDS)
def test_the_pick_names_the_field_select_price_raises_for(
    fields: dict[str, Any], options: dict[str, Any], field: PriceField
):
    record = session_quote(fields)

    assert quotes.price_or_no_price(record, **options) == NoPrice("AAPL", field)


@pytest.mark.parametrize("price_type", ["last_price", ""])
def test_the_pick_refuses_a_bad_price_type_as_select_price_does(price_type: object):
    record = build(StockQuote, quote())

    with pytest.raises(
        ValueError,
        match=rf"^price_type must be 'ask_price', 'bid_price' or None, not {re.escape(repr(price_type))}$",
    ):
        quotes.price_or_no_price(record, price_type=price_type)  # pyright: ignore[reportArgumentType] -- refused input


def test_a_quote_without_a_symbol_or_a_trade_gives_a_no_price_naming_no_symbol():
    record = build(StockQuote, quote(**{**NONE_OF_THE_TRADES, "symbol": None}))

    assert quotes.price_or_no_price(record) == NoPrice("", "last_trade_price")


def test_the_pick_is_one_object_on_every_path_and_never_exported():
    assert _lookups.price_or_no_price is quotes.price_or_no_price
    assert _market_data.price_or_no_price is quotes.price_or_no_price
    for namespace in (_market_data, _lookups, _company, _markets, greenrobin_stocks):
        assert "price_or_no_price" not in namespace.__all__
