"""Payloads, registrations and synthetic values for the watchlist tests.

The list and item payloads are copies of the committed replies under ``fixtures/``, with
made-up ids and names put over their values. The URLs are written out here, apart from
the library's own, so a test pins the URL a call sends to.
"""

import copy
from pathlib import Path
from typing import Any

from tests.conftest import API, HttpMock
from tests.shared_fixtures import read_fixture
from tests.support import edited

FIXTURES = Path(__file__).parent / "fixtures"

LISTS_URL = f"{API}/midlands/lists/default/"
ITEMS_URL = f"{API}/midlands/lists/items/"

LIST_1 = "1157a000-0000-4000-8000-000000000001"
LIST_2 = "1157a000-0000-4000-8000-000000000002"
LIST_3 = "1157a000-0000-4000-8000-000000000003"

ITEM_1 = "17e30000-0000-4000-8000-000000000001"
ITEM_2 = "17e30000-0000-4000-8000-000000000002"
ITEM_3 = "17e30000-0000-4000-8000-000000000003"


def load(name: str, n: int = 1) -> Any:
    """A committed reply, freshly parsed, so a test's edits never reach another test."""
    return read_fixture(FIXTURES / name / f"{n:03d}.json")


def watchlist(list_id: str = LIST_1, name: str = "Tech", **overrides: Any) -> dict[str, Any]:
    """The committed first list with a synthetic id and name, and any field overridden.

    Args:
        list_id: The list's id.
        name: Its ``display_name``.
        **overrides: Fields to set; ``REMOVED`` leaves one out.
    """
    entry: dict[str, Any] = copy.deepcopy(load("get_all_watchlists")["results"][0])
    entry["id"] = list_id
    entry["display_name"] = name
    return edited(entry, **overrides)


def option_watchlist(
    list_id: str = LIST_1, name: str = "Options", **overrides: Any
) -> dict[str, Any]:
    """The committed first list as an options watchlist: ``allowed_object_types`` is exactly
    ``["option_strategy"]``."""
    return watchlist(list_id, name, allowed_object_types=["option_strategy"], **overrides)


def item(item_id: str = ITEM_1, list_id: str = LIST_1, **overrides: Any) -> dict[str, Any]:
    """The committed first item with ``item_id`` and ``list_id`` set, then ``overrides``.

    An override of ``REMOVED`` leaves that field out.
    """
    entry: dict[str, Any] = copy.deepcopy(load("get_watchlist_by_name", 2)["results"][0])
    entry["id"] = item_id
    entry["list_id"] = list_id
    return edited(entry, **overrides)


def instrument_item(
    symbol: Any, object_id: Any, item_id: str = ITEM_1, **overrides: Any
) -> dict[str, Any]:
    """The committed first item as the first list's item for an instrument, then ``overrides``.

    Args:
        symbol: Its ``symbol``; ``REMOVED`` leaves it out.
        object_id: The instrument's id, its ``object_id``; ``REMOVED`` leaves it out.
        item_id: The item's id.
        **overrides: Fields to set; ``REMOVED`` leaves one out.
    """
    fields = {"symbol": symbol, "object_type": "instrument", "object_id": object_id}
    return item(item_id, LIST_1, **{**fields, **overrides})


def option_price(amount: str) -> dict[str, Any]:
    """A synthetic price object of an options watchlist item, with the keys a live item carried."""
    return {
        "amount": amount,
        "currency_code": "USD",
        "currency_id": "c0000000-0000-4000-8000-000000000001",
    }


def option_item(item_id: str = ITEM_1, list_id: str = LIST_1, **overrides: Any) -> dict[str, Any]:
    """A synthetic options watchlist item, then ``overrides``; ``REMOVED`` leaves a field out.

    No options item is committed as a fixture. Its keys and their formats are those of the one
    item a live read showed; every value is made up.
    """
    entry: dict[str, Any] = {
        "id": item_id,
        "list_id": list_id,
        "object_id": "0b7e0000-0000-4000-8000-000000000001",
        "object_type": "option_strategy",
        "owner_type": "synthetic",
        "strategy": "synthetic_strategy",
        "strategy_code": "0c9a0000-0000-4000-8000-000000000001_L1",
        "chain_symbol": "ZZQA",
        "name": "Synthetic option",
        "created_at": "2026-01-02T03:04:05.000000Z",
        "updated_at": "2026-01-02T03:04:05.000000Z",
        "weight": "1.5",
        "open_price": option_price("0.45"),
        "open_price_direction": "synthetic",
        "open_price_without_tvm": option_price("0.40"),
    }
    return edited(entry, **overrides)


def page(results: list[dict[str, Any]], next_link: str | None = None) -> dict[str, Any]:
    """A page in the committed shape, with a ``next`` link."""
    return {"next": next_link, "results": results}


def lists_link(number: int) -> str:
    """The ``next`` link to page ``number`` of the lists."""
    return f"{LISTS_URL}?cursor={number}"


def items_link(list_id: str, number: int) -> str:
    """The ``next`` link to page ``number`` of a list's items."""
    return f"{ITEMS_URL}?list_id={list_id}&cursor={number}"


def register_lists(http: HttpMock, *pages: list[dict[str, Any]]) -> None:
    """Register the lists' pages, each page's ``next`` linking to the following one."""
    for index, results in enumerate(pages, start=1):
        following = lists_link(index + 1) if index < len(pages) else None
        query = {} if index == 1 else {"cursor": str(index)}
        http.get(LISTS_URL, query=query, json=page(results, following))


def option_items_link(list_id: str, number: int) -> str:
    """The ``next`` link to page ``number`` of an options watchlist's items."""
    return f"{ITEMS_URL}?list_id={list_id}&load_all_attributes=false&cursor={number}"


def register_option_items(http: HttpMock, list_id: str, *pages: list[dict[str, Any]]) -> None:
    """Register an options watchlist's item pages, each ``next`` linking to the following one."""
    first = {"list_id": list_id, "load_all_attributes": "false"}
    for index, results in enumerate(pages, start=1):
        following = option_items_link(list_id, index + 1) if index < len(pages) else None
        query = first if index == 1 else {**first, "cursor": str(index)}
        http.get(ITEMS_URL, query=query, json=page(results, following))


def register_items(http: HttpMock, list_id: str, *pages: list[dict[str, Any]]) -> None:
    """Register a list's item pages, each page's ``next`` linking to the following one."""
    for index, results in enumerate(pages, start=1):
        following = items_link(list_id, index + 1) if index < len(pages) else None
        query = {"list_id": list_id} if index == 1 else {"list_id": list_id, "cursor": str(index)}
        http.get(ITEMS_URL, query=query, json=page(results, following))


def sent(http: HttpMock) -> list[str]:
    """Every request the mock received, as ``METHOD URL``, in order."""
    return [f"{call.request.method} {call.request.url}" for call in http.calls]


# The symbol edits: the market data quotes lookup they send, and the POST bodies

QUOTES_URL = f"{API}/quotes/"

AAPL_ID = "a0000000-0000-4000-8000-00000000aa01"
MSFT_ID = "a0000000-0000-4000-8000-00000000aa02"


def quote(symbol: str, instrument_id: str) -> dict[str, Any]:
    """The committed quote with a synthetic symbol and instrument."""
    entry: dict[str, Any] = copy.deepcopy(load("get_quotes")["results"][0])
    entry["symbol"] = symbol
    entry["instrument_id"] = instrument_id
    entry["instrument"] = f"{API}/instruments/{instrument_id}/"
    return entry


def register_quotes(
    http: HttpMock,
    symbols: list[str],
    results: list[dict[str, Any] | None] | None = None,
    **reply: Any,
) -> None:
    """Register the quotes request for ``symbols``, one batch: ``results``, or another ``reply``.

    Args:
        http: The suite mock.
        symbols: The symbols the lookup sends, in order.
        results: The quotes answered, ``None`` for a symbol Robinhood doesn't know.
        **reply: The mock's reply words instead, such as ``status=`` and ``json=``.
    """
    query = {"symbols": ",".join(symbols)}
    if not reply:
        reply = {"json": {"results": results}}
    http.get(QUOTES_URL, query=query, **reply)


def edit_body(list_id: str, instrument_id: str, operation: str) -> dict[str, Any]:
    """The exact JSON body of one edit POST."""
    return {
        list_id: [{"object_type": "instrument", "object_id": instrument_id, "operation": operation}]
    }


def edit_reply(number: int) -> dict[str, Any]:
    """A synthetic edit reply; the real one's fields aren't known."""
    return {"id": f"ed170000-0000-4000-8000-00000000000{number}", "synthetic": number}
