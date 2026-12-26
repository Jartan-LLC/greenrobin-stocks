"""The placement tests' fixtures, synthetic variants, replies and request records.

``fixtures/`` holds copies of scrubbed captures of Robinhood's answers:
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
from tests.docstring_raises import MAY_HAVE_BEEN_PLACED_FRAGMENT
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
ORDERS_URL = "https://api.robinhood.com/options/orders/"
ACCOUNTS_URL = f"{API}/accounts/"

# The listed accounts' numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
ACCOUNT_URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)

# The captured option: AAPL, 2026-01-02, strike 122.5555, a call.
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

# The captured ticks, and a synthetic schedule whose two ticks differ.
COMMITTED_TICKS = {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "1.55"}
SPLIT_TICKS = {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"}


def exactly(text: str) -> str:
    """A ``pytest.raises`` pattern matching exactly ``text``."""
    return f"^{re.escape(text)}$"


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def instrument_page() -> dict[str, Any]:
    """The captured ``instruments/?symbol=AAPL`` page, with the AAPL chain id."""
    return load("get_option_instrument_data")


def option_record(min_ticks: object = ...) -> dict[str, Any]:
    """The captured option record, read by id; ``min_ticks`` replaced when given."""
    record: dict[str, Any] = load("get_option_instrument_data_by_id")
    if min_ticks is not ...:
        record["min_ticks"] = min_ticks
    return record


def option_page(min_ticks: object = ...) -> dict[str, Any]:
    """The captured one-result search page; its option's ``min_ticks`` replaced when given."""
    page: dict[str, Any] = load("get_option_instrument_data", 2)
    if min_ticks is not ...:
        page["results"][0]["min_ticks"] = min_ticks
    return page


def order_answer() -> dict[str, Any]:
    """The captured order record, the answer to a placement."""
    return load("get_option_order_info")


def schedule(**ticks: str | None) -> OptionTickSchedule:
    """An ``OptionTickSchedule`` built from ``ticks``, a key left out being absent."""
    return build(OptionTickSchedule, dict(ticks))


# The account listing and its variants


def entries() -> list[dict[str, Any]]:
    """The copied listing's three entries, the first marked as the default."""
    listing = read_fixture(FIXTURES / "accounts.json")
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
    """One page of ``listed`` in the captured listing's shape."""
    return {"next": None, "previous": None, "results": listed}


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


def answer_post(http: HttpMock, number: str | None = None, **reply: Any) -> None:
    """Answer the order POST, by default with the captured order record."""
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
    ("order_buy_option_limit", (SYMBOL, 2, "open", "0.35"), _CONTRACT),
    ("order_sell_option_limit", (SYMBOL, 2, "close", "0.35"), _CONTRACT),
    ("order_buy_option_stop_limit", (SYMBOL, 2, "open", "0.40", "0.35"), _CONTRACT),
    ("order_sell_option_stop_limit", (SYMBOL, 2, "close", "0.30", "0.35"), _CONTRACT),
    ("order_buy_option_market", (SYMBOL, 1, "open"), _CONTRACT),
    ("order_sell_option_market", (SYMBOL, 1, "close"), _CONTRACT),
    ("order_buy_option_limit_by_id", (OPTION_ID, 2, "open", "0.35"), {}),
    ("order_sell_option_limit_by_id", (OPTION_ID, 2, "close", "0.35"), {}),
    ("order_buy_option_stop_limit_by_id", (OPTION_ID, 2, "open", "0.40", "0.35"), {}),
    (
        "order_sell_option_stop_limit_by_id",
        (OPTION_ID, 2, "close", "0.30", "0.35"),
        {},
    ),
    ("order_buy_option_market_by_id", (OPTION_ID, 1, "open"), {}),
    ("order_sell_option_market_by_id", (OPTION_ID, 1, "close"), {}),
]

# The price arguments each kind takes, in signature order.
PRICE_NAMES: dict[str, tuple[str, ...]] = {
    "limit": ("price",),
    "stop_limit": ("limit_price", "stop_price"),
    "market": (),
}


# Per-method helpers

METHODS = [name for name, _, _ in CALLS]
CALL_BY_NAME: dict[str, Call] = {call[0]: call for call in CALLS}
CONTRACT_METHODS = [name for name in METHODS if not name.endswith("_by_id")]
ID_METHODS = [name for name in METHODS if name.endswith("_by_id")]
PRICE_METHODS = [name for name in METHODS if "_market" not in name]
MARKET_METHODS = [name for name in METHODS if "_market" in name]
STOP_LIMIT_METHODS = [name for name in METHODS if "_stop_limit" in name]


def is_by_id(name: str) -> bool:
    """Whether the method names its option by id."""
    return name.endswith("_by_id")


def kind_of(name: str) -> str:
    """The method's kind: ``limit``, ``stop_limit`` or ``market``."""
    stem = name.removesuffix("_by_id")
    return next(kind for kind in ("stop_limit", "market", "limit") if stem.endswith(kind))


def contract_twin(name: str) -> str:
    """The contract method a ``_by_id`` method is the twin of."""
    return name.removesuffix("_by_id")


def answer_lookup(http: HttpMock, name: str, min_ticks: object = ...) -> None:
    """Answer the lookup the method makes, its option's ``min_ticks`` replaced when given."""
    if is_by_id(name):
        answer_id_lookup(http, option_record(min_ticks))
    else:
        answer_contract_lookup(http, option_page(min_ticks))


def lookup_requests(name: str) -> list[Sent]:
    """The lookup's requests for the method, in order."""
    return list(ID_LOOKUP if is_by_id(name) else CONTRACT_LOOKUP)


def call(client: Any, name: str) -> Any:
    """Call ``name`` with its valid call, the leading arguments by position."""
    _, leading, contract = CALL_BY_NAME[name]
    return getattr(client, name)(*leading, **contract)


def place(client: Any, name: str, **overrides: object) -> Any:
    """Call ``name`` with its valid call's arguments, all by keyword, ``overrides`` replacing."""
    _, leading, contract = CALL_BY_NAME[name]
    arguments = {**dict(zip(leading_names(name), leading, strict=True)), **contract, **overrides}
    return getattr(client, name)(**arguments)


def leading_names(name: str) -> tuple[str, ...]:
    """The method's positional parameters, in order."""
    first = "option_id" if is_by_id(name) else "symbol"
    return (first, "quantity", "position_effect", *PRICE_NAMES[kind_of(name)])


def answer_placement(http: HttpMock, name: str, listed: list[dict[str, Any]] | None = None) -> None:
    """Answer every read of a placement without ``account_number``, and its POST."""
    answer_lookup(http, name)
    answer_listing(http, listed)
    answer_post(http)


# The UnexpectedResponseError entry's may-have-been-placed warning, for a reply to the POST.
AFTER_THE_POST = (
    "After the POST, a reply that can't be read as an order, or holds no order id, raises it "
    "too, and the order may have been placed: see ``RequestFailedError``."
)
# A failure of the POST after it was sent carries the note naming the ref_id sent; an unreadable
# reply to the POST ends its message with the outcome naming it.
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)


def placed_outcome(ref_id: str) -> str:
    """The may-have-been-placed outcome naming ``ref_id``."""
    return f"{PLACED_OUTCOME}; its ref_id is {ref_id}"


def placed_note(ref_id: str) -> str:
    """The may-have-been-placed note naming ``ref_id``."""
    outcome = placed_outcome(ref_id)
    return f"{outcome[:1].upper()}{outcome[1:]}."


def sent_ref_id(http: HttpMock) -> str:
    """The ``ref_id`` of the last POST ``http`` received."""
    (*_, post) = (call for call in http.calls if call.request.method == "POST")
    return json.loads(post.request.content)["ref_id"]


# The whole RequestFailedError entry of every option placement, single leg and spread: its
# may-have-been-placed warning and where to find the order, on one line, as ``entries`` gives it.
OPTION_PLACEMENT_REQUEST_FAILED = (
    "A request failed. After some failures, such as a timeout or a 5xx, the order may have been "
    "placed: the error then says so, and its ``ref_id`` holds the ``ref_id`` sent. Find the order "
    "in the account it was sent to, as the ``OptionOrder`` with that ``ref_id`` among "
    "``get_all_option_orders(account_number=...)``, before placing it again; don't rely on "
    "Robinhood deduplicating a resent ``ref_id``. The Error handling page gives the full rules: "
    "https://jartan-llc.github.io/greenrobin-stocks/error-handling.html"
    f"#{MAY_HAVE_BEEN_PLACED_FRAGMENT}"
)
# Why a reply to the POST can't be read as an order, as the error message gives it.
NOT_AN_OBJECT = "OptionOrder: expected a JSON object"
NO_ID = "it has no id"
NO_BODY = "it has no body"


def without(record: dict[str, Any], field: str) -> dict[str, Any]:
    """``record`` without ``field``."""
    return {name: value for name, value in record.items() if name != field}


def posted(http: HttpMock) -> int:
    """How many POSTs ``http`` received."""
    return sum(call.request.method == "POST" for call in http.calls)
