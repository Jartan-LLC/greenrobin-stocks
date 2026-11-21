"""The cancels' fixtures, copied byte for byte from scrubbed captures of Robinhood's answers.

The module also builds their variants.

The baseline's ``1 limit buy, penny, 50% below/005.json`` and ``008.json`` are copied as
``limit_buy_resting/005.json`` and ``008.json``, so the tree holds no spaces or commas. Each
``load`` parses the file afresh, so a case that edits its copy into a synthetic variant never
changes another case's. Every variant keeps the captured shape and takes synthetic values only.
"""

import json
from pathlib import Path
from typing import Any

import httpx2

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"
# Each copy and the capture it was copied from.
COPIES = {
    "get_all_open_stock_orders/001.json": "get_all_open_stock_orders/001.json",
    "get_all_open_stock_orders/002.json": "get_all_open_stock_orders/002.json",
    "limit_buy_resting/005.json": "1 limit buy, penny, 50% below/005.json",
    "limit_buy_resting/008.json": "1 limit buy, penny, 50% below/008.json",
}

ORDERS_URL = "https://api.robinhood.com/orders/"
# The bound the harness's default fake clock (1_700_000_000.0) gives.
BOUND = "2022-11-14T10:13:20Z"
BOUNDED_QUERY = {"updated_at[gte]": BOUND}
# Cancel-all's read of the whole history: no bound.
FULL_QUERY: dict[str, str] = {}
# A synthetic account number.
ACCOUNT = "900000001"
REFUSAL_BODY: dict[str, Any] = {"detail": "Order can't be cancelled."}

Request = tuple[str, str, dict[str, str], bytes]


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def first_page() -> dict[str, Any]:
    """The committed first page of the open-orders read, every order's ``cancel`` null."""
    return load("get_all_open_stock_orders", 1)


def second_page() -> dict[str, Any]:
    """The committed second, last page."""
    return load("get_all_open_stock_orders", 2)


def resting_order() -> dict[str, Any]:
    """The baseline's resting limit buy, its ``cancel`` set."""
    return load("limit_buy_resting", 5)


def cancel_answer() -> Any:
    """The baseline's answer to that order's cancel: ``{}``."""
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
    """A page of ``orders`` in the committed page shape."""
    return {"next": link, "previous": None, "results": list(orders)}


def orders(count: int) -> list[dict[str, Any]]:
    """The first ``count`` committed orders of page 1, each still closed."""
    return first_page()["results"][:count]


def open_orders(count: int) -> list[dict[str, Any]]:
    """The first ``count`` committed orders of page 1, each made open."""
    return [made_open(order) for order in orders(count)]


def open_order_without_id() -> dict[str, Any]:
    """A committed order made open, then given a null ``id``."""
    order = made_open(first_page()["results"][5])
    order["id"] = None
    return order


# Reading requests


def requests(http: HttpMock) -> list[Request]:
    """Each request sent, in order: its method, URL without the query, query and body."""
    return [_request(call.request) for call in http.calls]


def _request(request: httpx2.Request) -> Request:
    url = request.url
    return request.method, f"{url.scheme}://{url.host}{url.path}", dict(url.params), request.content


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
