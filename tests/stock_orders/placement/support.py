"""The placement tests' fixtures, synthetic variants, replies and one valid call per method.

The files under ``fixtures/`` are recorded answers of Robinhood's with synthetic values.
``accounts.json`` is a recorded ``load_account_profile`` listing with the account number
replaced by ``900000001``, ``900000002`` and ``900000003`` in listed order, in every string
it appears in; its first account is the marked default. ``instruments.json`` and
``quotes.json`` are the instrument and quote reads of a limit buy, and ``order.json`` the
answer to that buy, left resting. Each loader parses the file afresh, so a case that edits
its copy never changes another case's; every variant keeps the recorded shape and takes
synthetic values.

``load`` names a file by its path under ``fixtures/`` and reads it through
``tests.shared_fixtures.read_fixture``, which takes a payload other packages share from its one
copy in ``tests/fixtures/``.
"""

import datetime
import inspect
from pathlib import Path
from typing import Any

from greenrobin_stocks import Client
from greenrobin_stocks._accounts._selection.operations import ACCOUNTS_URL, LISTING_PARAMS
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS, QUOTES
from greenrobin_stocks._stock_orders._history import ORDERS_URL
from greenrobin_stocks._stock_orders._placement import (
    generic_methods,
    market_methods,
    priced_methods,
    trailing_methods,
)
from tests.conftest import HttpMock, sent
from tests.harness import FakeClock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

# The listing's numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)
DEFAULT_URL, SECOND_URL, THIRD_URL = URLS

SYMBOL = "OCGN"
# The quote every placement reads unless a case sets its own: sub-$1 values.
ASK = "0.381250"
BID = "0.381249"
LAST = "0.3811"

Request = tuple[str, str, dict[str, str]]

LISTING_REQUEST: Request = ("GET", ACCOUNTS_URL, dict(LISTING_PARAMS))
POST_REQUEST: Request = ("POST", ORDERS_URL, {})


def load(name: str) -> Any:
    """Parse ``fixtures/<name>.json``, a new object on every call."""
    return read_fixture(FIXTURES / f"{name}.json")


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


def instrument(symbol: str = SYMBOL, *, tick: str | None = None) -> dict[str, Any]:
    """The recorded instrument record for ``symbol``, its ``min_tick_size`` set to ``tick``."""
    record = load("instruments")["results"][0]
    record["symbol"] = symbol
    record["min_tick_size"] = tick
    return record


INSTRUMENT_URL: str = instrument()["url"]


def quote(
    symbol: str = SYMBOL, *, ask: str | None = ASK, bid: str | None = BID, last: str | None = LAST
) -> dict[str, Any]:
    """The recorded quote for ``symbol`` with the given ask, bid and last trade price."""
    record = load("quotes")["results"][0]
    record.update(symbol=symbol, ask_price=ask, bid_price=bid, last_trade_price=last)
    return record


def order_answer() -> dict[str, Any]:
    """The recorded answer to an accepted order, ``fixtures/order.json``."""
    return load("order")


def rejection(shape: str, text: str) -> dict[str, list[str]]:
    """A recorded rejection body, ``"price"`` or ``"non-field"``, carrying ``text`` instead.

    ``fixtures/rejection-price.json`` is Robinhood's refusal of a limit buy priced off the
    tick, and ``fixtures/rejection-non-field.json`` its refusal of a stop-limit buy; each holds
    one field naming one reason.
    """
    [field] = load(f"rejection-{shape}")
    return {field: [text]}


def answer_listing(http: HttpMock, accounts: list[dict[str, Any]] | None = None) -> None:
    """Answer the account listing with ``accounts``, the default listed last when omitted."""
    http.get(
        ACCOUNTS_URL,
        query=LISTING_PARAMS,
        json=page(*(default_last() if accounts is None else accounts)),
    )


def answer_instrument(http: HttpMock, symbol: str = SYMBOL, *, tick: str | None = None) -> None:
    """Answer the instrument read for ``symbol``."""
    http.get(INSTRUMENTS, query={"symbol": symbol}, json=page(instrument(symbol, tick=tick)))


def answer_quote(http: HttpMock, **prices: str | None) -> None:
    """Answer the quote read for ``SYMBOL``, with ``ask``, ``bid`` or ``last`` set."""
    http.get(QUOTES, query={"symbols": SYMBOL}, json={"results": [quote(SYMBOL, **prices)]})


def answer_post(http: HttpMock, **reply: Any) -> None:
    """Answer the order POST: the recorded accepted order, unless ``reply`` says otherwise."""
    http.post(ORDERS_URL, **(reply or {"json": order_answer()}))


def answer_placement(
    http: HttpMock,
    accounts: list[dict[str, Any]] | None = None,
    /,
    *,
    tick: str | None = None,
    **prices: str | None,
) -> None:
    """Answer every read and the POST of one placement of ``SYMBOL``.

    The account read is the listing, of ``accounts`` or with the default listed last.
    """
    answer_listing(http, accounts)
    answer_instrument(http, tick=tick)
    answer_quote(http, **prices)
    answer_post(http)


def instrument_request(symbol: str = SYMBOL) -> Request:
    return ("GET", INSTRUMENTS, {"symbol": symbol})


def quote_request(symbol: str = SYMBOL) -> Request:
    return ("GET", QUOTES, {"symbols": symbol})


PLACEMENT_REQUESTS: list[Request] = [
    LISTING_REQUEST,
    instrument_request(),
    quote_request(),
    POST_REQUEST,
]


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
    """``bid_ask_timestamp`` for the run's fake clock: the local wall time, written as 3.4.16
    does.
    """
    moment = datetime.datetime.fromtimestamp(clock.now(), tz=datetime.UTC).astimezone()
    return moment.strftime("%Y-%m-%d %H:%M:%S.%f")


Call = tuple[str, tuple[object, ...], dict[str, object]]

# One valid call per method, each placing an order with the default quote.
CALLS: list[Call] = [
    ("order_buy_market", (SYMBOL, 10), {}),
    ("order_sell_market", (SYMBOL, 10), {}),
    ("order_buy_fractional_by_quantity", (SYMBOL, "0.5"), {}),
    ("order_sell_fractional_by_quantity", (SYMBOL, "0.5"), {}),
    ("order_buy_fractional_by_price", (SYMBOL, "1"), {}),
    ("order_sell_fractional_by_price", (SYMBOL, "1"), {}),
    ("order_buy_limit", (SYMBOL, 10, "0.3800"), {}),
    ("order_sell_limit", (SYMBOL, 10, "0.3800"), {}),
    ("order_buy_stop_loss", (SYMBOL, 10, "0.4"), {}),
    ("order_sell_stop_loss", (SYMBOL, 10, "0.37"), {}),
    ("order_buy_stop_limit", (SYMBOL, 10, "0.41", "0.4"), {}),
    ("order_sell_stop_limit", (SYMBOL, 10, "0.36", "0.37"), {}),
    ("order_buy_trailing_stop", (SYMBOL, 10, "50"), {"trail_type": "percentage"}),
    ("order_sell_trailing_stop", (SYMBOL, 10, "50"), {"trail_type": "percentage"}),
    ("order_trailing_stop", (SYMBOL, 10, "sell", "50"), {"trail_type": "percentage"}),
    ("order", (SYMBOL, 10, "buy"), {}),
]
METHODS: tuple[str, ...] = tuple(name for name, _, _ in CALLS)
CALL_BY_NAME: dict[str, Call] = {call[0]: call for call in CALLS}


def call_ids(call: Call) -> str:
    return call[0]


def parameters(name: str) -> list[str]:
    """The names of a method's parameters after ``self``."""
    return list(inspect.signature(getattr(Client, name)).parameters)[1:]


def arguments(name: str, **overrides: object) -> dict[str, Any]:
    """The method's valid call as keywords, with ``overrides`` replacing or adding some."""
    _, positional, keywords = CALL_BY_NAME[name]
    bound = dict(zip(parameters(name), positional, strict=False))
    return {**bound, **keywords, **overrides}


def taking(argument: str) -> list[str]:
    """The methods with a parameter named ``argument``, in ``METHODS`` order."""
    return [name for name in METHODS if argument in parameters(name)]


# Each order-kind module and its methods, in the order _placement's mixins derive from them.
GROUPS = {
    market_methods: {
        "order_buy_market",
        "order_buy_fractional_by_quantity",
        "order_buy_fractional_by_price",
        "order_sell_market",
        "order_sell_fractional_by_quantity",
        "order_sell_fractional_by_price",
    },
    priced_methods: {
        "order_buy_limit",
        "order_buy_stop_loss",
        "order_buy_stop_limit",
        "order_sell_limit",
        "order_sell_stop_loss",
        "order_sell_stop_limit",
    },
    trailing_methods: {
        "order_buy_trailing_stop",
        "order_sell_trailing_stop",
        "order_trailing_stop",
    },
    generic_methods: {"order"},
}
KIND_MODULES = tuple(GROUPS)
