"""The tax-lot sell tests' constants, fixtures, synthetic variants and replies.

The files under ``fixtures/`` are recorded answers of Robinhood's with synthetic values.
``accounts.json`` is a recorded ``load_account_profile`` listing with each entry's account
number replaced by ``900000001``, ``900000002`` and ``900000003`` in listed order, in every
string it appears in; its first account is the marked default. ``instrument.json`` and
``quote.json`` are the instrument and quote reads of a limit buy, ``order.json`` the answer
to that buy, left resting, and ``rejection.json`` Robinhood's refusal of a stop-limit buy. No
fixture holds a tax lot, so the lot ids are synthetic. Each loader parses its file afresh, so
a case that edits its copy never changes another case's.
"""

import datetime
import json
from pathlib import Path
from typing import Any

from greenrobin_stocks._accounts._selection.operations import ACCOUNTS_URL, LISTING_PARAMS
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS, QUOTES
from greenrobin_stocks._stock_orders._history import ORDERS_URL
from tests.conftest import HttpMock, sent
from tests.harness import FakeClock

FIXTURES = Path(__file__).parent / "fixtures"

# The listing's numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)
DEFAULT_URL, SECOND_URL, THIRD_URL = URLS

SYMBOL = "OCGN"
LOT_A = "lot-0a1b2c3d"
LOT_B = "lot-4e5f6a7b"
LOT_IDS = (LOT_A, LOT_B)
# Every value a message or record must not carry: numbers, their URLs and the lot ids.
PLANTED = (*NUMBERS, *URLS, *LOT_IDS)

# The quote every sale reads unless a case sets its own: sub-$1 values.
ASK = "0.381250"
BID = "0.381249"

# The lots: one whole, one fractional.
LOTS: list[dict[str, object]] = [
    {"open_lot_id": LOT_A, "quantity": "10"},
    {"open_lot_id": LOT_B, "quantity": "0.5"},
]
# Two whole-share lots, for a limit sell.
WHOLE_LOTS: list[dict[str, object]] = [
    {"open_lot_id": LOT_A, "quantity": "10"},
    {"open_lot_id": LOT_B, "quantity": "5"},
]

Request = tuple[str, str, dict[str, str]]

LISTING_REQUEST: Request = ("GET", ACCOUNTS_URL, dict(LISTING_PARAMS))
INSTRUMENT_REQUEST: Request = ("GET", INSTRUMENTS, {"symbol": SYMBOL})
QUOTE_REQUEST: Request = ("GET", QUOTES, {"symbols": SYMBOL})
POST_REQUEST: Request = ("POST", ORDERS_URL, {})
SALE_REQUESTS: list[Request] = [LISTING_REQUEST, INSTRUMENT_REQUEST, QUOTE_REQUEST, POST_REQUEST]


def account_request(number: str) -> Request:
    """The one-account read of ``number``."""
    return ("GET", f"{ACCOUNTS_URL}{number}/", {})


def load(name: str) -> Any:
    """Parse ``fixtures/<name>.json``, a new object on every call."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def entries() -> list[dict[str, Any]]:
    """The copied listing's three accounts, the marked default first."""
    return load("accounts")["results"]


def default_last() -> list[dict[str, Any]]:
    """The three accounts reordered so the marked default is listed last."""
    first, *rest = entries()
    return [*rest, first]


def marked(*markers: bool) -> list[dict[str, Any]]:
    """The three accounts with ``is_default`` set to ``markers``, in listed order."""
    accounts = entries()
    for account, marker in zip(accounts, markers, strict=True):
        account["is_default"] = marker
    return accounts


def page(*items: dict[str, Any]) -> dict[str, Any]:
    """One page of ``items`` in the recorded listing's shape."""
    return {"next": None, "previous": None, "results": list(items)}


def instrument(*, tick: str | None = None) -> dict[str, Any]:
    """The recorded instrument record for ``SYMBOL``, its ``min_tick_size`` set to ``tick``."""
    record = load("instrument")["results"][0]
    record["symbol"] = SYMBOL
    record["min_tick_size"] = tick
    return record


INSTRUMENT_URL: str = instrument()["url"]


def quote(*, ask: str | None = ASK, bid: str | None = BID) -> dict[str, Any]:
    """The recorded quote for ``SYMBOL`` with the given ask and bid."""
    record = load("quote")["results"][0]
    record.update(symbol=SYMBOL, ask_price=ask, bid_price=bid)
    return record


def order_answer() -> dict[str, Any]:
    """The recorded answer to an accepted order, ``fixtures/order.json``."""
    return load("order")


def rejection(text: str) -> dict[str, list[str]]:
    """The recorded rejection body's shape, carrying ``text`` as its one reason."""
    [field] = load("rejection")
    return {field: [text]}


def answer_listing(http: HttpMock, accounts: list[dict[str, Any]] | None = None) -> None:
    """Answer the account listing with ``accounts``, the default listed last when omitted."""
    http.get(
        ACCOUNTS_URL,
        query=LISTING_PARAMS,
        json=page(*(default_last() if accounts is None else accounts)),
    )


def answer_sale(
    http: HttpMock,
    *,
    account: str | None = None,
    tick: str | None = None,
    post: dict[str, Any] | None = None,
    **prices: str | None,
) -> None:
    """Answer every read and the POST of one sale of ``SYMBOL``.

    The account read is the listing, the default listed last, or ``account``'s record; the
    quote has ``ask`` or ``bid`` set when given; the POST answers with ``post`` (``HttpMock``
    reply words) or the recorded accepted order.
    """
    if account is None:
        answer_listing(http)
    else:
        record = next(entry for entry in entries() if entry["account_number"] == account)
        http.get(f"{ACCOUNTS_URL}{account}/", json=record)
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=page(instrument(tick=tick)))
    http.get(QUOTES, query={"symbols": SYMBOL}, json={"results": [quote(**prices)]})
    http.post(ORDERS_URL, **(post or {"json": order_answer()}))


def requests(http: HttpMock) -> list[Request]:
    """Each request sent, in order: its method, URL without the query, and query."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def posted(http: HttpMock) -> dict[str, Any]:
    """The body of the one order POST sent."""
    [body] = [sent(call)[2] for call in http.calls if call.request.method == "POST"]
    return body


def expected_timestamp(clock: FakeClock) -> str:
    """``bid_ask_timestamp`` for the run's fake clock: the local wall time, as 3.4.16 writes it."""
    moment = datetime.datetime.fromtimestamp(clock.now(), tz=datetime.UTC).astimezone()
    return moment.strftime("%Y-%m-%d %H:%M:%S.%f")
