"""The trading-record tests' lookups, URLs and synthetic tax lots.

The instrument and quote answers are the captured ones, copied once and reduced to one
synthetic symbol, ``ABCD``, and one synthetic instrument id; the quote's two extended-hours
prices are null, so the latest price is its ``last_trade_price``, which each case sets.
No tax-lot payload was captured, so the lots are synthetic, with the keys reported in
upstream robin_stocks PR 1648 (never seen in an answer here) and the captured pages'
encodings: decimal strings for amounts and quantities, JSON booleans, UUIDs for the
instrument and order ids, and the lot ids and dates as strings.
"""

from typing import Any

from tests.accounts.records.support import API, FIRST, Request, get, load
from tests.conftest import HttpMock

SYMBOL = "ABCD"
INSTRUMENT_ID = "0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b"
ORDER_ID = "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"

INSTRUMENTS = f"{API}/instruments/"
QUOTES = f"{API}/quotes/"
MARGIN_CALLS = f"{API}/margin/calls/"

INSTRUMENT_REQUEST = get(INSTRUMENTS, symbol=SYMBOL)
QUOTE_REQUEST = get(QUOTES, symbols=SYMBOL)
# The open-lot query, but for the price each case computes.
OPEN_LOT_QUERY = {"sort_type": "date", "sort_direction": "DESC", "fetch_max_abs_values": "true"}


def day_trades_url(number: str) -> str:
    return f"{API}/accounts/{number}/recent_day_trades/"


def open_lots_url(number: str) -> str:
    return f"{API}/tax_lots/open/{number}/{INSTRUMENT_ID}/"


def order_lots_url(kind: str, order_id: str = ORDER_ID) -> str:
    return f"{API}/tax_lots/order/{order_id}/{kind}/"


def order_lot_query(number: str) -> dict[str, str]:
    return {"account_number": number, "fetch_max_abs_values": "true"}


def open_lots_request(number: str, price: str) -> Request:
    return get(open_lots_url(number), **OPEN_LOT_QUERY, price=price)


def order_lots_request(kind: str, number: str) -> Request:
    return get(order_lots_url(kind), **order_lot_query(number))


def answer_instrument(http: HttpMock, *, known: bool = True) -> None:
    """Answer ``ABCD``'s instrument lookup: its instrument, or no result when not ``known``."""
    answer = load("instrument")
    if not known:
        answer["results"] = []
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=answer)


def answer_quote(http: HttpMock, price: str | None) -> None:
    """Answer ``ABCD``'s quote, whose latest price is ``price`` (none when ``None``)."""
    answer = load("quote")
    answer["results"][0]["last_trade_price"] = price
    http.get(QUOTES, query={"symbols": SYMBOL}, json=answer)


def lot_uuid(n: int) -> str:
    """The ``n``-th synthetic UUID of a lot's order."""
    return f"3c4d5e6f-7a8b-4c9d-8e0f-{n:012d}"


def open_lot(n: int, number: str = FIRST) -> dict[str, Any]:
    """The ``n``-th synthetic open lot of ``ABCD`` in ``number``'s account, with the keys PR 1648 reports."""
    return {
        "account_number": number,
        "instrument_id": INSTRUMENT_ID,
        "open_lot_id": f"OL-{n:04d}",
        "open_tran_type": "buy",
        "order_id": lot_uuid(n),
        "quantity": f"{n}.50000000",
        "quantity_available": f"{n}.25000000",
        "book_cost_basis": "18.52",
        "tax_cost_basis": "18.5185",
        "book_proceeds": "0.00",
        "open_date": "2026-01-02",
        "term": "short_term",
        "is_selectable": n % 2 == 1,
        "cost_per_share": "12.345678",
    }


def selected_lot(n: int, number: str = FIRST) -> dict[str, Any]:
    """The ``n``-th synthetic lot ``ORDER_ID`` selected, with the keys PR 1648 reports."""
    return {
        "id": f"SL-{n:04d}",
        "original_quantity": f"{n}.50000000",
        "active_quantity": f"{n}.00000000",
        "account_number": number,
        "instrument_id": INSTRUMENT_ID,
        "order_id": ORDER_ID,
        "open_lot_id": f"OL-{n:04d}",
        "tax_cost_basis_per_share": "12.345678",
        "term": "long_term",
        "tax_lot_open_date": "2025-01-02",
    }


def closed_lot(n: int, number: str = FIRST) -> dict[str, Any]:
    """The ``n``-th synthetic lot ``ORDER_ID`` closed: issue 73 names no key, so these are guesses."""
    return {
        "account_number": number,
        "open_lot_id": f"OL-{n:04d}",
        "order_id": ORDER_ID,
        "quantity": f"{n}.00000000",
    }
