"""The history's fixtures, recorded answers with synthetic values, and their variants.

``fixtures/get_all_stock_orders/001.json`` and ``002.json`` are the two pages of a recorded
orders list, ``fixtures/get_stock_order_info/001.json`` a recorded one-order read,
``fixtures/get_instruments_by_symbols/001.json`` the recorded ``instruments/?symbol=AAPL``
page, and ``fixtures/placement_answer/001.json`` the recorded answer to a resting limit buy.
Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic variant
never changes another case's. Every variant keeps the recorded shape and takes synthetic
values only.

A fixture ``tests/shared_fixtures.py``'s ``SHARED`` lists is read from its one copy in
``tests/fixtures/``, since other packages answer with the same payload.
"""

from pathlib import Path
from typing import Any

import httpx2
import pytest

from tests.accounts.selection import support as selection
from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
ORDERS_URL = f"{API}/orders/"
INSTRUMENTS_URL = f"{API}/instruments/"
EMPTY_PAGE: dict[str, Any] = {"next": None, "previous": None, "results": []}


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def first_page() -> dict[str, Any]:
    """The recorded first page of the orders list."""
    return load("get_all_stock_orders", 1)


def second_page() -> dict[str, Any]:
    """The recorded second, last page of the orders list."""
    return load("get_all_stock_orders", 2)


def all_orders() -> list[dict[str, Any]]:
    """Both pages' orders, in list order."""
    return first_page()["results"] + second_page()["results"]


def first_order() -> dict[str, Any]:
    """The recorded first order of the list: filled, with one execution."""
    return first_page()["results"][0]


def one_order() -> dict[str, Any]:
    """The recorded one-order read."""
    return load("get_stock_order_info")


def instrument_page() -> dict[str, Any]:
    """The recorded ``instruments/?symbol=AAPL`` page."""
    return load("get_instruments_by_symbols")


def placement_answer() -> dict[str, Any]:
    """The recorded answer to a resting limit buy: ``unconfirmed``, ``cancel`` set."""
    return load("placement_answer")


# The link page 1 gives to page 2, read from the fixtures.
PAGE_2_URL: str = first_page()["next"]
# The account every recorded order names, read from the fixtures: the listing's default here.
RECORDED_ACCOUNT: str = first_order()["account"].split("/")[-2]
# The orders read of the default account.
DEFAULT_QUERY = {"account_numbers": RECORDED_ACCOUNT}
# A listed number holding letters, for the letter-case cases.
LETTERED = "5QR00002"
# Thirteen synthetic account numbers, one more than a request names.
THIRTEEN = tuple(f"9{n:08}" for n in range(1, 14))
# The made-up instrument two of the recorded orders are on.
GOOGL_ID = "beefcafe-0000-4000-8000-000000000002"
ONE_ORDER_URL = f"{ORDERS_URL}{one_order()['id']}/"


def page(*orders: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``orders`` in the recorded page shape."""
    return {"next": link, "previous": None, "results": list(orders)}


# Synthetic variants


def quantity_one_order() -> dict[str, Any]:
    """The first order with a quantity of exactly one share, as Robinhood writes it."""
    order = first_order()
    order["quantity"] = "1.00000000"
    return order


def unreadable_order() -> dict[str, Any]:
    """The first order with an ``average_price`` that isn't a number."""
    order = first_order()
    order["average_price"] = "not-a-number"
    return order


# A field and a value of it the model can't read.
UNREADABLE_FIELDS: list[Any] = [
    pytest.param("quantity", ["synthetic"], id="decimal"),
    pytest.param("created_at", "2026-13-45T99:00:00Z", id="timestamp"),
]


def partly_filled_cancelled_order() -> dict[str, Any]:
    """A recorded cancelled order, given one fill before it was cancelled."""
    order = next(o for o in second_page()["results"] if o["state"] == "cancelled")
    execution = first_order()["executions"][0]
    order["cumulative_quantity"] = execution["quantity"]
    order["executions"] = [execution]
    return order


def unfilled_cancelled_order() -> dict[str, Any]:
    """A recorded cancelled order, with nothing filled."""
    return next(o for o in first_page()["results"] if o["state"] == "cancelled")


def cancellable_order() -> dict[str, Any]:
    """The first order, with a ``cancel`` URL set as Robinhood sets one."""
    order = first_order()
    order["cancel"] = f"{ORDERS_URL}{order['id']}/cancel/"
    return order


def googl_page() -> dict[str, Any]:
    """The recorded page retold as ``GOOGL``'s, the instrument of ``GOOGL_ID``."""
    found = instrument_page()
    found["results"][0].update(
        id=GOOGL_ID,
        url=f"{INSTRUMENTS_URL}{GOOGL_ID}/",
        quote=f"{API}/quotes/GOOGL/",
        fundamentals=f"{API}/fundamentals/GOOGL/",
        splits=f"{INSTRUMENTS_URL}{GOOGL_ID}/splits/",
        symbol="GOOGL",
        simple_name="Alphabet",
        name="Alphabet Inc.",
        bloomberg_unique="XX0000000000000002",
        tradable_chain_id="beefcafe-0000-4000-8001-000000000002",
    )
    return found


def instrument_page_without_id() -> dict[str, Any]:
    """The recorded instrument page, its record without an ``id``."""
    found = instrument_page()
    del found["results"][0]["id"]
    return found


def account_url(number: str) -> str:
    """The URL Robinhood names account ``number`` by in an order's ``account``."""
    return f"{API}/accounts/{number}/"


def in_account(order: dict[str, Any], number: str | None) -> dict[str, Any]:
    """``order`` with its ``account`` URL naming account ``number``, or null for ``None``."""
    order["account"] = None if number is None else account_url(number)
    return order


def listed(*numbers: str) -> list[dict[str, Any]]:
    """Copied listing entries numbered ``numbers``, in that order, the first marked as the default."""
    default, other, _ = selection.entries()
    return [
        selection.renumbered(default if index == 0 else other, number)
        for index, number in enumerate(numbers)
    ]


# Registering replies and reading requests


def answer_listing(http: HttpMock, *numbers: str) -> None:
    """Answer the account listing with one entry per number; the recorded account alone by default."""
    entries = listed(*(numbers or (RECORDED_ACCOUNT,)))
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json=selection.page(*entries))


def register_list(http: HttpMock, query: dict[str, str] | None = None) -> None:
    """Answer the recorded two-page list: page 1 at ``query`` (the default's by default), then 2."""
    http.get(ORDERS_URL, query=DEFAULT_QUERY if query is None else query, json=first_page())
    http.get(PAGE_2_URL, json=second_page())


def requests(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Each request sent, in order: its method, URL without the query, and query."""
    return [_request(call.request.method, call.request.url) for call in http.calls]


def _request(method: str, url: httpx2.URL) -> tuple[str, str, dict[str, str]]:
    return method, f"{url.scheme}://{url.host}{url.path}", dict(url.params)


LISTING_REQUEST = ("GET", selection.ACCOUNTS, selection.LISTING_QUERY)
# The listing read, then the two page requests of the recorded list of the default account.
LIST_REQUESTS: list[tuple[str, str, dict[str, str]]] = [
    LISTING_REQUEST,
    ("GET", ORDERS_URL, DEFAULT_QUERY),
    _request("GET", httpx2.URL(PAGE_2_URL)),
]
