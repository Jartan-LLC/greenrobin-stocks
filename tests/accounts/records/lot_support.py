"""The trading-record tests' lookups, URLs and synthetic tax lots.

The instrument answer is the captured one, copied once and reduced to one synthetic symbol,
``ABCD``, and one synthetic instrument id.
No tax-lot payload was captured: the live reads recorded key names and value forms only, so
the lots are synthetic. An open lot has the keys live answers carried, less ``is_wash_sale``,
which ``TaxLot`` doesn't declare and whose type no recorded answer shows, plus ``order_id``,
which no live lot carried and ``TaxLot`` doesn't declare, so a case can check that it stays in
``.raw``. A selected lot and a closed lot each have the keys a live answer carried.
Every lot has the live answers' encodings: decimal strings for amounts and quantities, JSON
booleans, UUIDs for the instrument and order ids, and the lot ids and dates as strings. A
closed lot's two keys the live answer sent as null are null.
An open-lot read first reads each asked account's open positions; a held position is the copied
open position renumbered to its account and set to hold one symbol in one instrument.
"""

from typing import Any

from tests.accounts.records.support import (
    API,
    FIRST,
    POSITIONS,
    Request,
    account_url,
    answer_pages,
    get,
    load,
    open_positions,
)
from tests.conftest import HttpMock
from tests.support import edited

SYMBOL = "ABCD"
INSTRUMENT_ID = "0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b"
ORDER_ID = "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"

INSTRUMENTS = f"{API}/instruments/"
MARGIN_CALLS = f"{API}/margin/calls/"

INSTRUMENT_REQUEST = get(INSTRUMENTS, symbol=SYMBOL)
OPEN_LOT_QUERY = {"sort_type": "date", "sort_direction": "DESC", "fetch_max_abs_values": "true"}


def day_trades_url(number: str) -> str:
    return f"{API}/accounts/{number}/recent_day_trades/"


def open_lots_url(number: str, instrument_id: str = INSTRUMENT_ID) -> str:
    return f"{API}/tax_lots/open/{number}/{instrument_id}/"


def order_lots_url(kind: str, order_id: str = ORDER_ID) -> str:
    return f"{API}/tax_lots/order/{order_id}/{kind}/"


def order_lot_query(number: str) -> dict[str, str]:
    return {"account_number": number, "fetch_max_abs_values": "true"}


def open_lots_request(number: str, instrument_id: str = INSTRUMENT_ID) -> Request:
    return get(open_lots_url(number, instrument_id), **OPEN_LOT_QUERY)


def held_position(
    number: str = FIRST, *, symbol: object = SYMBOL, instrument_id: object = INSTRUMENT_ID
) -> dict[str, Any]:
    """``number``'s open position holding ``symbol`` in the instrument ``instrument_id``."""
    [entry] = open_positions()
    return edited(
        entry,
        account=account_url(number),
        account_number=number,
        symbol=symbol,
        instrument_id=instrument_id,
        instrument=f"{INSTRUMENTS}{instrument_id}/",
        url=f"{POSITIONS}{number}/{instrument_id}/",
    )


def answer_positions(http: HttpMock, number: str = FIRST, *held: dict[str, Any]) -> None:
    """Answer ``number``'s open-position read with ``held``, none by default."""
    answer_pages(http, POSITIONS, list(held), nonzero="true", account_number=number)


def positions_request(number: str = FIRST) -> Request:
    """The open-position read of ``number``'s account an open-lot read sends first."""
    return get(POSITIONS, nonzero="true", account_number=number)


def order_lots_request(kind: str, number: str) -> Request:
    return get(order_lots_url(kind), **order_lot_query(number))


def answer_instrument(http: HttpMock, *, known: bool = True, with_id: bool = True) -> None:
    """Answer ``ABCD``'s instrument lookup: its instrument, or no result when not ``known``.

    Without ``with_id``, the instrument's ``id`` is null.
    """
    answer = load("instrument")
    if not known:
        answer["results"] = []
    elif not with_id:
        answer["results"][0]["id"] = None
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=answer)


def lot_uuid(n: int) -> str:
    """The ``n``-th synthetic UUID of a lot's order."""
    return f"3c4d5e6f-7a8b-4c9d-8e0f-{n:012d}"


def open_lot(n: int, number: str = FIRST) -> dict[str, Any]:
    """The ``n``-th synthetic open lot of ``ABCD`` in ``number``'s account, with ``order_id``."""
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
    """The ``n``-th synthetic lot ``ORDER_ID`` selected, with the keys a live answer carried."""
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
    """The ``n``-th synthetic lot ``ORDER_ID`` closed, with the keys a live answer carried."""
    return {
        "account_number": number,
        "book_cost_basis": "18.52",
        "book_proceeds": "20.10",
        "close_date": "2026-02-03",
        "close_fee": "0.02",
        "close_lot_id": f"5e6f7a8b-9c0d-4e1f-8a2b-{n:012d}",
        "close_order_uuid": ORDER_ID,
        "close_tran_type": "sell",
        "cost_per_share": None,
        "fees": "0.02",
        "instrument_id": INSTRUMENT_ID,
        "is_gk_sync": True,
        "is_wash_sale": None,
        "open_date": "2026-01-02",
        "open_fee": "0.00",
        "open_lot_id": f"7a8b9c0d-1e2f-4a3b-8c4d-{n:012d}",
        "open_tran_type": "buy",
        "quantity": f"{n}.00000000",
        "realized_gain_loss": "1.58",
        "tax_cost_basis": "18.5185",
        "tax_gain_loss": "1.5815",
        "term": "short_term",
    }
