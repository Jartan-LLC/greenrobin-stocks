"""The placement tests' fixtures, synthetic variants, replies and request records.

``fixtures/`` holds copies of the committed payloads in ``specs/public-release/fixtures/``:
the option lookup's instrument and search pages, its by-id record, an order answer, and the
account listing with the scrubbed account number replaced by a distinct synthetic number per
account, in every string it appears in. Each loader parses its file afresh, so a case that
edits its copy into a variant never changes another case's. URLs are written here as
literals, not read from the code under test.
"""

import json
import re
from pathlib import Path
from typing import Any, TypeAlias

from greenrobin_stocks._accounts._selection.operations import LISTING_PARAMS
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options import OptionTickSchedule
from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
ORDERS_URL = "https://api.robinhood.com/options/orders/"
ACCOUNTS_URL = f"{API}/accounts/"

# The listed accounts' numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
ACCOUNT_URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)

# The committed option: AAPL, 2026-01-02, strike 122.5555, a call.
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
OPTION_URL = f"{OPTION_INSTRUMENTS}{OPTION_ID}/"
CHAIN_ID = "a50bba50-4c31-5da0-93db-f4b4d3781d5c"
SYMBOL, EXPIRATION, STRIKE, OPTION_TYPE = ("aapl", "2026-01-02", "122.5555", "call")
# The query the lookup's search for that contract sends.
CONTRACT_QUERY = {
    "chain_id": CHAIN_ID,
    "chain_symbol": "AAPL",
    "state": "active",
    "expiration_dates": EXPIRATION,
    "strike_price": STRIKE,
    "type": OPTION_TYPE,
}

# The committed ticks, and a synthetic schedule whose two ticks differ.
COMMITTED_TICKS = {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "1.55"}
SPLIT_TICKS = {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"}


def exactly(text: str) -> str:
    """A ``pytest.raises`` pattern matching exactly ``text``."""
    return f"^{re.escape(text)}$"


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def instrument_page() -> dict[str, Any]:
    """The committed ``instruments/?symbol=AAPL`` page, with the AAPL chain id."""
    return load("get_option_instrument_data")


def option_record(min_ticks: object = ...) -> dict[str, Any]:
    """The committed option record, read by id; ``min_ticks`` replaced when given."""
    record: dict[str, Any] = load("get_option_instrument_data_by_id")
    if min_ticks is not ...:
        record["min_ticks"] = min_ticks
    return record


def option_page(min_ticks: object = ...) -> dict[str, Any]:
    """The committed one-result search page; its option's ``min_ticks`` replaced when given."""
    page: dict[str, Any] = load("get_option_instrument_data", 2)
    if min_ticks is not ...:
        page["results"][0]["min_ticks"] = min_ticks
    return page


def order_answer() -> dict[str, Any]:
    """The committed order record, the answer to a placement."""
    return load("get_option_order_info")


def schedule(**ticks: str | None) -> OptionTickSchedule:
    """An ``OptionTickSchedule`` built from ``ticks``, a key left out being absent."""
    return build(OptionTickSchedule, dict(ticks))


# The account listing and its variants


def entries() -> list[dict[str, Any]]:
    """The copied listing's three entries, the first marked as the default."""
    listing = json.loads((FIXTURES / "accounts.json").read_text(encoding="utf-8"))
    return listing["results"]


def default_last() -> list[dict[str, Any]]:
    """The three entries reordered so the marked default is listed last."""
    first, *rest = entries()
    return [*rest, first]


def marked(*markers: bool) -> list[dict[str, Any]]:
    """The three entries with ``is_default`` set to ``markers``, in listed order."""
    listed = entries()
    for entry, marker in zip(listed, markers, strict=True):
        entry["is_default"] = marker
    return listed


def listing_page(listed: list[dict[str, Any]]) -> dict[str, Any]:
    """One page of ``listed`` in the committed listing's shape."""
    return {"next": None, "previous": None, "results": listed}


def account_record(number: str) -> dict[str, Any]:
    """The copied listing's entry for ``number``."""
    return next(entry for entry in entries() if entry["account_number"] == number)


# Replies


def answer_contract_lookup(http: HttpMock, page: dict[str, Any] | None = None) -> None:
    """Answer the lookup by contract: the instrument read, then the contract's search."""
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=option_page() if page is None else page)


def answer_id_lookup(http: HttpMock, record: dict[str, Any] | None = None) -> None:
    """Answer the lookup by id: one read of the option."""
    http.get(OPTION_URL, query={}, json=option_record() if record is None else record)


def answer_listing(http: HttpMock, listed: list[dict[str, Any]] | None = None) -> None:
    """Answer the account listing, by default with the default account listed last."""
    http.get(
        ACCOUNTS_URL,
        query=LISTING_PARAMS,
        json=listing_page(default_last() if listed is None else listed),
    )


def answer_account(http: HttpMock, number: str) -> None:
    """Answer the read of one account."""
    http.get(f"{ACCOUNTS_URL}{number}/", query={}, json=account_record(number))


def answer_post(http: HttpMock, number: str | None = None, **reply: Any) -> None:
    """Answer the order POST, by default with the committed order record."""
    query = {} if number is None else {"account_numbers": number}
    http.post(ORDERS_URL, query=query, **(reply or {"json": order_answer()}))


# Request records

# One request as (method, URL without its query, query parameters, decoded JSON body or None).
Sent: TypeAlias = tuple[str, str, dict[str, str], Any]


def requests(http: HttpMock) -> list[Sent]:
    """Every request the mock received, in order."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
            json.loads(call.request.content) if call.request.content else None,
        )
        for call in http.calls
    ]


CONTRACT_LOOKUP: list[Sent] = [
    ("GET", INSTRUMENTS, {"symbol": "AAPL"}, None),
    ("GET", OPTION_INSTRUMENTS, CONTRACT_QUERY, None),
]
ID_LOOKUP: list[Sent] = [("GET", OPTION_URL, {}, None)]
LISTING: Sent = ("GET", ACCOUNTS_URL, dict(LISTING_PARAMS), None)


def account_read(number: str) -> Sent:
    """The read of one account."""
    return ("GET", f"{ACCOUNTS_URL}{number}/", {}, None)


def order_post(body: Any, number: str | None = None) -> Sent:
    """The order POST with ``body``."""
    return ("POST", ORDERS_URL, {} if number is None else {"account_numbers": number}, body)


# One valid sub-$1 call per single-leg method: (name, positional arguments, keywords).

Call: TypeAlias = tuple[str, tuple[object, ...], dict[str, object]]

_CONTRACT: dict[str, object] = {
    "expiration_date": EXPIRATION,
    "strike": STRIKE,
    "option_type": OPTION_TYPE,
}

CALLS: list[Call] = [
    ("order_buy_option_limit", (SYMBOL, 2, "open", "debit", "0.35"), _CONTRACT),
    ("order_sell_option_limit", (SYMBOL, 2, "close", "credit", "0.35"), _CONTRACT),
    ("order_buy_option_stop_limit", (SYMBOL, 2, "open", "debit", "0.40", "0.35"), _CONTRACT),
    ("order_sell_option_stop_limit", (SYMBOL, 2, "close", "credit", "0.30", "0.35"), _CONTRACT),
    ("order_buy_option_market", (SYMBOL, 1, "open", "debit"), _CONTRACT),
    ("order_sell_option_market", (SYMBOL, 1, "close", "credit"), _CONTRACT),
    ("order_buy_option_limit_by_id", (OPTION_ID, 2, "open", "debit", "0.35"), {}),
    ("order_sell_option_limit_by_id", (OPTION_ID, 2, "close", "credit", "0.35"), {}),
    ("order_buy_option_stop_limit_by_id", (OPTION_ID, 2, "open", "debit", "0.40", "0.35"), {}),
    (
        "order_sell_option_stop_limit_by_id",
        (OPTION_ID, 2, "close", "credit", "0.30", "0.35"),
        {},
    ),
    ("order_buy_option_market_by_id", (OPTION_ID, 1, "open", "debit"), {}),
    ("order_sell_option_market_by_id", (OPTION_ID, 1, "close", "credit"), {}),
]

# The price arguments each kind takes, in signature order.
PRICE_NAMES: dict[str, tuple[str, ...]] = {
    "limit": ("price",),
    "stop_limit": ("limit_price", "stop_price"),
    "market": (),
}
