"""Order history fixtures, copied byte for byte from scrubbed captures of Robinhood's answers.

Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic variant
never changes another case's. Every variant keeps the captured shape and takes synthetic
values only. No captured order is open (each has ``cancel_url`` ``null``), so the open
orders are variants.
"""

from pathlib import Path
from typing import Any

import httpx2

from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture
from tests.support import LETTERED_QR1

FIXTURES = Path(__file__).parent / "fixtures"

# Written out, so no case reads the URL from the code under test.
OPTION_ORDERS_URL = "https://api.robinhood.com/options/orders/"
PAGE_2_URL = f"{OPTION_ORDERS_URL}?cursor=synthetic-2"
# Two synthetic account numbers, and a synthetic order id with digits in it.
ACCOUNT_1 = "900000001"
ACCOUNT_2 = "900000002"
# The account every captured order names, listed as the default.
DEFAULT_ACCOUNT = "122222222"
LISTING_URL = "https://api.robinhood.com/accounts/"
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
LISTING_REQUEST = ("GET", LISTING_URL, LISTING_QUERY)
ORDER_ID = "90000000-1111-4222-8333-444444444444"
ORDER_CANCEL_URL = f"{OPTION_ORDERS_URL}{ORDER_ID}/cancel/"

EMPTY_PAGE: dict[str, Any] = {"next": None, "previous": None, "results": []}
REFUSAL = {"detail": "This order can't be cancelled."}
# The note on an error that stops cancel-all once a cancel was sent; format it with the
# cancelled, failed and not-attempted counts.
STOPPED_NOTE = (
    "Cancel-all stopped during a cancel, which may have been accepted."
    " Cancelled: {}. Failed: {}. Not attempted: {}."
    " Run cancel_all_option_orders again with the same account_number to cancel the rest,"
    " or read get_all_option_orders with the same account_number for the orders that still"
    " have a cancel_url."
    " That read raises UnreadableFieldError if any order in the account's history can't be"
    " read, and running cancel_all_option_orders again still works then."
)
# The rule-breaking ids the order-id check refuses with ValueError, and some it refuses
# with TypeError. "." and ".." hold no separator, yet name another URL once the URL's dot
# segments are removed.
REFUSED_IDS = [
    "",
    "a/b",
    "a?b",
    "a#b",
    ".",
    "..",
    "a.b",
    "%2e%2e",
    "a b",
    "a\\b",
    "a\tb",
    "a\u00e9",
]
NON_STRING_IDS = [None, 123]


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def list_page() -> dict[str, Any]:
    """The captured orders list: one page of eight orders, filled and cancelled."""
    return load("get_all_option_orders")


def all_orders() -> list[dict[str, Any]]:
    """The captured list's orders, in list order."""
    return list_page()["results"]


def first_order() -> dict[str, Any]:
    """The captured list's first order: filled, one leg with one execution."""
    return all_orders()[0]


def one_order() -> dict[str, Any]:
    """The captured one-order read."""
    return load("get_option_order_info")


ONE_ORDER_URL = f"{OPTION_ORDERS_URL}{one_order()['id']}/"


def page(*orders: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``orders`` in the captured page shape."""
    return {"next": link, "previous": None, "results": list(orders)}


# Synthetic variants


def two_pages() -> tuple[dict[str, Any], dict[str, Any]]:
    """The captured list split in two pages, five orders then three, linked by ``next``."""
    orders = all_orders()
    return page(*orders[:5], link=PAGE_2_URL), page(*orders[5:])


def open_order(n: int = 0) -> dict[str, Any]:
    """Captured order ``n``, made open: ``queued``, with a ``cancel_url`` for its id."""
    order = all_orders()[n]
    order["state"] = "queued"
    order["cancel_url"] = f"{OPTION_ORDERS_URL}{order['id']}/cancel/"
    return order


def cancel_url_empty_order() -> dict[str, Any]:
    """An order whose ``cancel_url`` is ``""``, which reads as absent."""
    order = open_order(1)
    order["cancel_url"] = ""
    return order


def open_order_without_id(n: int = 1) -> dict[str, Any]:
    """An open order whose ``id`` Robinhood left out."""
    order = open_order(n)
    del order["id"]
    return order


def unreadable_strike_order() -> dict[str, Any]:
    """The first order with a leg ``strike_price`` that isn't a number."""
    order = first_order()
    order["legs"][0]["strike_price"] = "not-a-number"
    return order


# The ways a variant's record is malformed: a ``ref_id`` that isn't a UUID, or a value its
# decimal, timestamp or first leg's strike field can't read. Only those in
# ``UNREADABLE`` are unreadable: ``ref_id`` is read as text.
MALFORMED = ("ref_id", "decimal", "timestamp", "leg")
UNREADABLE = ("decimal", "timestamp", "leg")
# Each unreadable kind's field, as the error message names it.
UNREADABLE_PATHS = {
    "decimal": "OptionOrder.quantity:",
    "timestamp": "OptionOrder.updated_at:",
    "leg": "OptionOrder.legs[0].strike_price:",
}
NON_UUID_REF_ID = "synthetic-ref-1"


def malformed(order: dict[str, Any], kind: str) -> dict[str, Any]:
    """``order`` malformed the ``MALFORMED`` way ``kind`` names."""
    if kind == "ref_id":
        order["ref_id"] = NON_UUID_REF_ID
    elif kind == "decimal":
        order["quantity"] = "not-a-number"
    elif kind == "timestamp":
        order["updated_at"] = "not-a-timestamp"
    else:
        order["legs"][0]["strike_price"] = "not-a-number"
    return order


def written_ratio_order() -> dict[str, Any]:
    """The first order with its leg's ``ratio_quantity`` written as a decimal string."""
    order = first_order()
    order["legs"][0]["ratio_quantity"] = "1.000000"
    return order


def cancelled_answer() -> dict[str, Any]:
    """An order object as a cancel's answer: the first order, ``cancelled``."""
    order = first_order()
    order["state"] = "cancelled"
    return order


def of_account(order: dict[str, Any], account_number: str | None) -> dict[str, Any]:
    """``order`` with its ``account_number`` set to ``account_number``."""
    order["account_number"] = account_number
    return order


# Registering replies and reading requests


def listing_entry(number: str, *, is_default: bool) -> dict[str, Any]:
    """An account listing entry: the fields a collection read reads, and a URL."""
    return {"account_number": number, "is_default": is_default, "url": f"{LISTING_URL}{number}/"}


LISTED = (DEFAULT_ACCOUNT, ACCOUNT_1, ACCOUNT_2, LETTERED_QR1)


def register_listing(http: HttpMock, *entries: dict[str, Any]) -> None:
    """Answer the account listing with ``entries``; by default ``LISTED``, the first marked."""
    listed = entries or tuple(
        listing_entry(number, is_default=number == DEFAULT_ACCOUNT) for number in LISTED
    )
    http.get(LISTING_URL, query=LISTING_QUERY, json=page(*listed))


def account_query(number: str = DEFAULT_ACCOUNT, **more: str) -> dict[str, str]:
    """The orders read's query for one account, with the other parameters ``more`` gives."""
    return {"account_numbers": number, **more}


def register_two_pages(http: HttpMock, query: dict[str, str] | None = None) -> None:
    """Answer the two-page list: page 1 at ``query`` (none by default), then page 2."""
    first, second = two_pages()
    http.get(OPTION_ORDERS_URL, query=query or {}, json=first)
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, json=second)


def requests(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Each request sent, in order: its method, URL without the query, and query."""
    return [_request(call.request.method, call.request.url) for call in http.calls]


def bodies(http: HttpMock) -> list[bytes]:
    """Each request's body, in order."""
    return [call.request.content for call in http.calls]


def _request(method: str, url: httpx2.URL) -> tuple[str, str, dict[str, str]]:
    return method, f"{url.scheme}://{url.host}{url.path}", dict(url.params)


def page_requests(query: dict[str, str] | None = None) -> list[tuple[str, str, dict[str, str]]]:
    """The two page requests of the two-page list, page 1 at ``query``."""
    return [
        ("GET", OPTION_ORDERS_URL, query or {}),
        ("GET", OPTION_ORDERS_URL, {"cursor": "synthetic-2"}),
    ]


def cancel_request(order_id: str) -> tuple[str, str, dict[str, str]]:
    """The cancel POST for ``order_id``, as ``requests`` lists it."""
    return ("POST", f"{OPTION_ORDERS_URL}{order_id}/cancel/", {})
