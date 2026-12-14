"""The cancels' fixtures, recorded answers with synthetic values, and their variants.

``fixtures/get_all_open_stock_orders/001.json`` and ``002.json`` are the two pages of a
recorded open-orders read. ``fixtures/limit_buy_resting/005.json`` is the recorded answer to a
resting limit buy, and ``008.json`` the answer to its cancel. Each ``load`` parses the file
afresh, so a case that edits its copy into a synthetic variant never changes another case's.
Every variant keeps the recorded shape and takes synthetic values only.

``load`` names a file by its path under ``fixtures/`` and reads it through
``tests.shared_fixtures.read_fixture``, which takes a payload other packages share from its one
copy in ``tests/fixtures/``.
"""

from pathlib import Path
from typing import Any

import httpx2
import pytest

from tests.accounts.selection import support as selection
from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture
from tests.stock_orders.history.fixtures import RECORDED_ACCOUNT, UNREADABLE_FIELDS

FIXTURES = Path(__file__).parent / "fixtures"
COPIES = {
    "get_all_open_stock_orders/001.json",
    "get_all_open_stock_orders/002.json",
    "limit_buy_resting/005.json",
    "limit_buy_resting/008.json",
}

ORDERS_URL = "https://api.robinhood.com/orders/"
# The account every recorded order names, as in history's fixtures: the listing's default.
ACCOUNT = RECORDED_ACCOUNT
# The bound the harness's default fake clock (1_700_000_000.0) gives.
BOUND = "2022-11-14T10:13:20Z"
BOUNDED_QUERY = {"account_numbers": ACCOUNT, "updated_at[gte]": BOUND}
# Cancel-all's read of the whole history: no bound.
FULL_QUERY: dict[str, str] = {"account_numbers": ACCOUNT}
REFUSAL_BODY: dict[str, Any] = {"detail": "Order can't be cancelled."}

Request = tuple[str, str, dict[str, str], bytes]


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def first_page() -> dict[str, Any]:
    """The recorded first page of the open-orders read, every order's ``cancel`` null."""
    return load("get_all_open_stock_orders", 1)


def second_page() -> dict[str, Any]:
    """The recorded second, last page."""
    return load("get_all_open_stock_orders", 2)


def resting_order() -> dict[str, Any]:
    """The recorded answer to a resting limit buy, its ``cancel`` set."""
    return load("limit_buy_resting", 5)


def cancel_answer() -> Any:
    """The recorded answer to that order's cancel: ``{}``."""
    return load("limit_buy_resting", 8)


PAGE_2_URL: str = first_page()["next"]


def cancel_url(order_id: str) -> str:
    """The URL a cancel of ``order_id`` is sent to."""
    return f"{ORDERS_URL}{order_id}/cancel/"


def made_open(order: dict[str, Any]) -> dict[str, Any]:
    """``order`` with its ``cancel`` set as Robinhood sets one for an order still open."""
    order["cancel"] = cancel_url(order["id"])
    return order


def page(*orders: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``orders`` in the recorded page shape."""
    return {"next": link, "previous": None, "results": list(orders)}


def orders(count: int) -> list[dict[str, Any]]:
    """The first ``count`` recorded orders of page 1, each still closed."""
    return first_page()["results"][:count]


def open_orders(count: int) -> list[dict[str, Any]]:
    """The first ``count`` recorded orders of page 1, each made open."""
    return [made_open(order) for order in orders(count)]


def open_order_without_id() -> dict[str, Any]:
    """A recorded order made open, then given a null ``id``."""
    order = made_open(first_page()["results"][5])
    order["id"] = None
    return order


def with_value(order: dict[str, Any], field: str, value: object) -> dict[str, Any]:
    """``order`` with its ``field`` set to ``value``."""
    order[field] = value
    return order


# The fields the model can't read, a ref_id that isn't a UUID and an id the model refuses: the
# open-order reads never build a closed order, so none of these stops them.
UNREADABLE_CLOSED_FIELDS: list[Any] = [
    *UNREADABLE_FIELDS,
    pytest.param("ref_id", "synthetic-ref", id="ref-id"),
    pytest.param("id", "synthetic-id", id="id"),
]


# Reading requests


def requests(http: HttpMock) -> list[Request]:
    """Each request sent, in order: its method, URL without the query, query and body."""
    return [_request(call.request) for call in http.calls]


def _request(request: httpx2.Request) -> Request:
    url = request.url
    return request.method, f"{url.scheme}://{url.host}{url.path}", dict(url.params), request.content


LISTING_READ: Request = ("GET", selection.ACCOUNTS, selection.LISTING_QUERY, b"")


def bounded_read(query: dict[str, str] | None = None) -> Request:
    """The one-page bounded read: its GET with ``query`` (the default bound by default)."""
    return ("GET", ORDERS_URL, BOUNDED_QUERY if query is None else query, b"")


def full_read(query: dict[str, str] | None = None) -> Request:
    """Cancel-all's one-page read of the whole history: its GET with ``query`` (none by default)."""
    return ("GET", ORDERS_URL, FULL_QUERY if query is None else query, b"")


def page_2_read() -> Request:
    """The GET of page 1's ``next`` link."""
    url = httpx2.URL(PAGE_2_URL)
    return ("GET", f"{url.scheme}://{url.host}{url.path}", dict(url.params), b"")


def cancel(order_id: str) -> Request:
    """The cancel of ``order_id``: one POST, no query, no body."""
    return ("POST", cancel_url(order_id), {}, b"")
