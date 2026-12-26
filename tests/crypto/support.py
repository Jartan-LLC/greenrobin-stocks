"""Payloads, registrations and checks for the crypto tests.

The payloads are copies of the committed fixtures, which ``read_fixture`` reads from
``tests/crypto/fixtures/`` or, for a path ``tests/shared_fixtures.py`` lists, from
``tests/fixtures/``, and synthetic ones in their shape, with made-up ids and values: no
fixture holds a crypto account or a position, nor a BTC or DOGE pair. The URLs are written
out here, apart from the library's own, so a test pins the URL a read sends to.
"""

import copy
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.entries import PLACED_OUTCOME
from tests.conftest import API, NUMMUS, HttpMock
from tests.shared_fixtures import read_fixture
from tests.support import ANSWER_CLAUSE, edited

FIXTURES = Path(__file__).parent / "fixtures"

ACCOUNTS_URL = f"{NUMMUS}/accounts/"
PAIRS_URL = f"{NUMMUS}/currency_pairs/"
HOLDINGS_URL = f"{NUMMUS}/holdings/"

# The pair id of the committed quote and historicals fixtures, both for BTCUSD.
QUOTE_PAIR_ID = "ff517ab3-6e7a-57bb-8dc1-c6e47a106ad6"
DOGE_PAIR_ID = "d0ce0000-0000-4000-8000-000000000001"
CURRENCY_ID = "c0de0000-0000-4000-8000-000000000002"
ACCOUNT_ID = "acc00000-0000-4000-8000-000000000003"
USER_ID = "05e40000-0000-4000-8000-000000000004"

# How a request can fail: an HTTP error, a timeout, a transport error or a malformed body. No
# status the request path retries.
FAILURES: list[Any] = [
    pytest.param(({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError), id="500"),
    pytest.param(
        ({"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError), id="timeout"
    ),
    pytest.param(({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError), id="connect"),
    pytest.param(({"body": "not json"}, UnexpectedResponseError), id="not-json"),
]
# A paginated read can also be answered with a page that has no results list.
PAGE_FAILURES: list[Any] = [
    *FAILURES,
    pytest.param(({"json": {"next": None}}, UnexpectedResponseError), id="no-results"),
]
# Each failure: the mock's reply, and the request path's class the call raises.
Failure = tuple[dict[str, Any], type[RequestFailedError]]

# Ids a pair or order id check refuses: empty, or holding a character other than an ASCII
# letter, a digit or "-". Among them the path separators and dot segments, "%" (which could
# encode one), a backslash (which a server may read as "/"), a space, and the control
# characters that make httpx2 raise rather than send.
REFUSED_IDS = [
    "",
    "a/b",
    "a?b",
    "a#b",
    "%2e%2e",
    "a%2fb",
    ".",
    "..",
    "/",
    "?",
    "#",
    "%",
    "a\\b",
    "..\\cancel",
    "a b",
    "a\tb",
    "a\nb",
    "a\x00b",
    "a\u00e9b",
    "a_b",
]


def on_client(call: Callable[[Client], object]) -> Callable[[Client], object]:
    """Return ``call`` as is: a case's call on its client, so a lambda's parameter is typed."""
    return call


def on_symbol(call: Callable[[Client, Any], object]) -> Callable[[Client, Any], object]:
    """Return ``call`` as is: a lookup on a client of any symbol, typed as ``on_client``."""
    return call


def quote_url(pair_id: str) -> str:
    return f"{API}/marketdata/forex/quotes/{pair_id}/"


def historicals_url(pair_id: str) -> str:
    return f"{API}/marketdata/forex/historicals/{pair_id}/"


def fixture(function: str, number: str = "001") -> Any:
    """A fresh decoded copy of a committed fixture, so a test may change it."""
    return read_fixture(FIXTURES / function / f"{number}.json")


def page(*items: Any) -> dict[str, Any]:
    """One page holding ``items``, with no next page."""
    return {"next": None, "previous": None, "results": list(items)}


def pair(code: str, pair_id: str) -> dict[str, Any]:
    """A copy of the fixture's first pair, for the asset ``code`` under ``pair_id``."""
    result = copy.deepcopy(fixture("get_crypto_currency_pairs")["results"][0])
    result["id"] = pair_id
    result["symbol"] = f"{code}-USD"
    result["asset_currency"]["code"] = code
    return result


def pairs_page(*extra: dict[str, Any]) -> dict[str, Any]:
    """The fixture's pairs page, with ``extra`` pairs appended."""
    result = fixture("get_crypto_currency_pairs")
    result["results"].extend(extra)
    return result


def _btc_pair_with(field: str, value: Any, *, nested: bool = False) -> dict[str, Any]:
    result = pair("BTC", QUOTE_PAIR_ID)
    (result["asset_currency"] if nested else result)[field] = value
    return result


# A pairs-list item that isn't the DOGE pair, with the error building it raises and the match
# keys it malforms: ``"code"`` for the lookups by symbol, ``"id"`` for the lookup by id. A
# lookup reads its key on every item and raises on a malformed one; it ignores the rest.
UNREADABLE_OTHER_PAIRS: list[Any] = [
    pytest.param(
        _btc_pair_with("min_order_size", "not a number"),
        r"^CryptoCurrencyPair\.min_order_size: expected a decimal number"
        f"; {re.escape(ANSWER_CLAUSE)}$",
        (),
        id="number",
    ),
    pytest.param(
        _btc_pair_with("id", "not-a-uuid"),
        rf"^CryptoCurrencyPair\.id: expected a hyphenated UUID; {re.escape(ANSWER_CLAUSE)}$",
        ("id",),
        id="id-not-a-uuid",
    ),
    pytest.param(
        "not a pair",
        rf"^CryptoCurrencyPair: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
        ("code", "id"),
        id="not-an-object",
    ),
    pytest.param(
        _btc_pair_with("asset_currency", "BTC"),
        r"^CryptoCurrencyPair\.asset_currency: expected a JSON object"
        f"; {re.escape(ANSWER_CLAUSE)}$",
        ("code",),
        id="asset-currency-not-an-object",
    ),
    pytest.param(
        _btc_pair_with("code", 5, nested=True),
        r"^CryptoCurrencyPair\.asset_currency\.code: expected a string"
        f"; {re.escape(ANSWER_CLAUSE)}$",
        ("code",),
        id="code-not-text",
    ),
    pytest.param(
        _btc_pair_with("id", 5),
        rf"^CryptoCurrencyPair\.id: expected a hyphenated UUID; {re.escape(ANSWER_CLAUSE)}$",
        ("id",),
        id="id-not-text",
    ),
]


def account(**fields: Any) -> dict[str, Any]:
    """A synthetic crypto account, in the keys 3.4.16's docstring lists, ``fields`` replacing."""
    return {
        "id": ACCOUNT_ID,
        "user_id": USER_ID,
        "status": "active",
        "status_reason_code": "synthetic-reason",
        "apex_account_number": "SYNTHETIC1",
        "rhs_account_number": "SYNTHETIC2",
        "created_at": "2026-01-02T03:04:05.123456-05:00",
        "updated_at": "2026-02-03T04:05:06Z",
        **fields,
    }


def currency(code: str = "DOGE") -> dict[str, Any]:
    """A synthetic crypto currency, in the shape of the pairs fixture's."""
    return {
        "code": code,
        "id": CURRENCY_ID,
        "increment": "0.000000000000000001",
        "name": "Synthetic coin",
        "type": "cryptocurrency",
    }


def position(quantity: str | None, **fields: Any) -> dict[str, Any]:
    """A synthetic holding of ``quantity``; ``None`` leaves the quantity out."""
    result: dict[str, Any] = {
        "id": "b0b00000-0000-4000-8000-000000000005",
        "account_id": ACCOUNT_ID,
        "quantity_available": "1.000000000000000000",
        "quantity_held_for_buy": "0.000000000000000000",
        "quantity_held_for_sell": "0.250000000000000000",
        "currency": currency(),
        "created_at": "2026-01-02T03:04:05.000000-04:00",
        "updated_at": "2026-02-03T04:05:06.000Z",
        **fields,
    }
    if quantity is not None:
        result["quantity"] = quantity
    return result


def next_link(url: str, query: dict[str, str], cursor: int) -> str:
    """A synthetic ``next`` link to page ``cursor`` of ``url``, on the same host."""
    return f"{url}?{urlencode({**query, 'cursor': str(cursor)})}"


def register_crypto_account(http: HttpMock) -> None:
    """Answer the crypto account listing with one account, the listing the reads send first."""
    http.get(ACCOUNTS_URL, query={}, json=page(account()))


def register_pages(
    http: HttpMock, url: str, items: list[Any], *, per_page: int, query: dict[str, str]
) -> None:
    """Answer a read of ``url`` with ``items`` split into linked pages of ``per_page``.

    Each page is registered with its exact query, the first with ``query`` alone, so no
    registration answers another page's request.
    """
    chunks = [items[start : start + per_page] for start in range(0, len(items), per_page)]
    for index, chunk in enumerate(chunks):
        last = index == len(chunks) - 1
        link = None if last else next_link(url, query, index + 1)
        page_query = query if index == 0 else {**query, "cursor": str(index)}
        http.get(url, query=page_query, json={"next": link, "previous": None, "results": chunk})


def sent_requests(http: HttpMock) -> list[tuple[str, str]]:
    """Every request sent, as its method and its URL without the query, in order."""
    return [
        (call.request.method, str(call.request.url).split("?", maxsplit=1)[0])
        for call in http.calls
    ]


def sent_query(http: HttpMock, index: int = -1) -> dict[str, str]:
    """The query of one sent request, the last by default."""
    return dict(http.calls[index].request.url.params)


def watch_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture the package's records at every level, so their absence means something."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


def assert_nothing_logged(caplog: pytest.LogCaptureFixture) -> None:
    """No record from any ``greenrobin_stocks`` logger, at any level: for checks that send nothing."""
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks")] == []


def assert_not_logged_instead(caplog: pytest.LogCaptureFixture) -> None:
    """No crypto record, and no package record at WARNING or above: a failure raised, not logged.

    The request path's own DEBUG and INFO records are left alone.
    """
    package = [r for r in caplog.records if r.name.startswith("greenrobin_stocks")]
    assert [r for r in package if r.name.startswith("greenrobin_stocks._crypto")] == []
    assert [r for r in package if r.levelno >= logging.WARNING] == []


# Crypto orders. The URL is written out here, apart from placement.py's.
ORDERS_URL = f"{NUMMUS}/orders/"


def placed_note(ref_id: str) -> str:
    """The note a failed order POST sent with ``ref_id`` carries.

    Every order docstring quotes it with ``<ref_id>`` for the id. It is built from the library's
    clause as ``noting_outcome`` writes it, so no copy can drift from it.
    """
    return f"{PLACED_OUTCOME[:1].upper()}{PLACED_OUTCOME[1:]}; its ref_id is {ref_id}."


# A synthetic DOGE pair's increments, as Robinhood writes them, chosen so a
# sub-$1 quote of 0.05555555 is off the price increment and a by-dollar quantity rounds.
PRICE_INCREMENT = "0.000001000000000000"
QUANTITY_STEP = "0.100000000000000000"
QUOTE_PRICE = "0.05555555"
ORDER_ID = "0dde0000-0000-4000-8000-000000000006"
REF_ID = "4ef00000-0000-4000-8000-000000000007"
FUNDING_SOURCE_ID = "f0d50000-0000-4000-8000-000000000009"
EXECUTION_ID = "e0ec0000-0000-4000-8000-00000000000e"


def order_pair(**overrides: Any) -> dict[str, Any]:
    """The synthetic DOGE pair with the order increments; ``overrides`` replace or remove keys."""
    result = pair("DOGE", DOGE_PAIR_ID)
    result["min_order_price_increment"] = PRICE_INCREMENT
    result["min_order_quantity_increment"] = QUANTITY_STEP
    return edited(result, **overrides)


# Other synthetic DOGE pairs, for an order's choice among the pairs one symbol names.
EUR_PAIR_ID = "e0e00000-0000-4000-8000-0000000000ee"
SECOND_USD_PAIR_ID = "d0ce0000-0000-4000-8000-0000000000d2"


def quoted_pair(quote: str, pair_id: str) -> dict[str, Any]:
    """The synthetic DOGE order pair, quoted in the currency ``quote``, under ``pair_id``."""
    result = order_pair(id=pair_id, symbol=f"DOGE-{quote}")
    result["quote_currency"]["code"] = quote
    return result


def order_quote(**overrides: Any) -> dict[str, Any]:
    """The copied sub-$1 DOGE quote, for the synthetic pair; ``overrides`` replace or remove keys."""
    result = fixture("crypto_buy_doge")
    result["id"] = DOGE_PAIR_ID
    result["ask_price"] = QUOTE_PRICE
    result["bid_price"] = QUOTE_PRICE
    return edited(result, **overrides)


def order_reply(**overrides: Any) -> dict[str, Any]:
    """A synthetic order reply; ``overrides`` replace or remove fields."""
    return edited(
        {
            "id": ORDER_ID,
            "ref_id": REF_ID,
            "account_id": ACCOUNT_ID,
            "currency_pair_id": DOGE_PAIR_ID,
            "side": "buy",
            "type": "limit",
            "state": "unconfirmed",
            "time_in_force": "gtc",
            "price": "0.010000000000000000",
            "quantity": "10.000000000000000000",
            "cumulative_quantity": "0.000000000000000000",
            "created_at": "2026-01-02T03:04:05.123456-05:00",
            "updated_at": "2026-02-03T04:05:06Z",
            "fees": [],
            "canceled_at": "2026-02-03T04:05:30Z",
            "canceled_quantity": "1.000000000000000000",
            "currency_code": "USD",
            "derived_state": "synthetic_derived_state",
            "entered_price": "0.020000000000000000",
            "executions": [],
            "funding_source_id": FUNDING_SOURCE_ID,
            "initiator_type": "synthetic_initiator_type",
            "is_quantity_variable": False,
            "is_visible_to_user": True,
            "net_rounded_estimated_notional": "0.10",
            "net_rounded_executed_notional": "0.11",
            "placed_agent": "synthetic_placed_agent",
            "rounded_estimated_notional_with_estimated_fee": "0.12",
            "rounded_executed_notional": "0.13",
            "rounded_executed_notional_with_fee": "0.14",
            "speculative": False,
            "state_group": "synthetic_state_group",
            "synthetic_extra": "kept in raw",
        },
        **overrides,
    )


_DEFAULT: Any = object()


def _synthetic_account() -> dict[str, Any]:
    return account()


def register_order_reads(
    http: HttpMock, *, account: Any = _DEFAULT, pairs: Any = _DEFAULT, quote: Any = None
) -> None:
    """Answer an order's reads: the crypto account, the pairs and, when given, the quote.

    ``account=None`` answers with no crypto account; ``pairs`` is a pairs page; ``quote``
    a quote payload for the synthetic pair, registered only when given.
    """
    if account is _DEFAULT:
        account = _synthetic_account()
    http.get(ACCOUNTS_URL, query={}, json=page() if account is None else page(account))
    http.get(PAIRS_URL, query={}, json=pairs_page(order_pair()) if pairs is _DEFAULT else pairs)
    if quote is not None:
        http.get(quote_url(DOGE_PAIR_ID), json=quote)


def count(http: HttpMock, method: str, url: str) -> int:
    """How many requests of ``method`` to ``url`` (query left out) were sent."""
    return sent_requests(http).count((method, url))


def posted_bodies(http: HttpMock) -> list[dict[str, Any]]:
    """The decoded JSON body of every POST sent, in order."""
    return [json.loads(c.request.content) for c in http.calls if c.request.method == "POST"]


def posted_body(http: HttpMock) -> dict[str, Any]:
    """The decoded JSON body of the one POST sent; fails unless exactly one was."""
    (body,) = posted_bodies(http)
    return body


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


@dataclass(frozen=True)
class Branch:
    """One order call with valid arguments, and the price and quantity it sends.

    The values hold for ``register_order_reads`` with the default pair and, for a market
    branch, ``order_quote()``: every price is below $1, and the market prices and the
    by-dollar quantities change under rounding. A market price is the quote, 0.05555555, with
    Robinhood's collar: 0.0561111055 for a buy, rounded down, and 0.0527777725 for a sell,
    rounded up. A market by-dollar quantity is sized from the quote, not that price.
    """

    call: Callable[[Client], object]
    side: str
    market: bool
    by_dollar: bool
    price: str
    quantity: str


def _branch(call: Callable[[Client], object], side: str, kind: str) -> Branch:
    market, by_dollar = kind.startswith("market"), kind.endswith("dollar")
    price = {"buy": "0.056111", "sell": "0.052778"}[side] if market else "0.010000"
    quantity = "10"
    if by_dollar:
        price, quantity = (price, "18.1") if market else ("0.05", "20")
    return Branch(call, side, market, by_dollar, price, quantity)


# The wrappers, then order_crypto's branches on each side.
BRANCHES: list[Any] = [
    pytest.param(
        _branch(on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")), "buy", "market"),
        id="order_buy_crypto_by_quantity",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")), "sell", "market"
        ),
        id="order_sell_crypto_by_quantity",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_buy_crypto_by_price("DOGE", "1")), "buy", "market-dollar"
        ),
        id="order_buy_crypto_by_price",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), "sell", "market-dollar"
        ),
        id="order_sell_crypto_by_price",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.010000")), "buy", "limit"
        ),
        id="order_buy_crypto_limit",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_sell_crypto_limit("DOGE", "10", "0.010000")),
            "sell",
            "limit",
        ),
        id="order_sell_crypto_limit",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", "0.05")),
            "buy",
            "limit-dollar",
        ),
        id="order_buy_crypto_limit_by_price",
    ),
    pytest.param(
        _branch(
            on_client(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.05")),
            "sell",
            "limit-dollar",
        ),
        id="order_sell_crypto_limit_by_price",
    ),
    *(
        pytest.param(_branch(call, side, kind), id=f"order_crypto-{side}-{kind}")
        for side in ("buy", "sell")
        for kind, call in (
            ("market", on_client(lambda c, s=side: c.order_crypto("DOGE", "10", s))),
            (
                "market-dollar",
                on_client(lambda c, s=side: c.order_crypto("DOGE", "1", s, amount_in="price")),
            ),
            (
                "limit",
                on_client(
                    lambda c, s=side: c.order_crypto("DOGE", "10", s, limit_price="0.010000")
                ),
            ),
            (
                "limit-dollar",
                on_client(
                    lambda c, s=side: c.order_crypto(
                        "DOGE", "1", s, amount_in="price", limit_price="0.05"
                    )
                ),
            ),
        )
    ),
]


# Crypto order history and cancels. The URLs are written out here, apart from
# history.py's, so a test pins the URL a read or cancel sends to.
ORDER_ID_A = "a0de0000-0000-4000-8000-00000000000a"
ORDER_ID_B = "b0de0000-0000-4000-8000-00000000000b"
ORDER_ID_C = "c0de0000-0000-4000-8000-00000000000c"
# A history field ``CryptoOrder`` can't read, with the value sent: a decimal, a timestamp, a
# boolean and an ``executions`` element.
UNREADABLE_ORDER_FIELDS: list[Any] = [
    pytest.param("average_price", "not a number", id="decimal"),
    pytest.param("created_at", "not a time", id="timestamp"),
    pytest.param("speculative", "not a boolean", id="boolean"),
    pytest.param("executions", [{"notional": "not a number"}], id="execution"),
]
# The ``CryptoOrder`` fields typed from the live order history reads, in declaration order.
LIVE_READ_ORDER_FIELDS = (
    *("canceled_at", "canceled_quantity", "currency_code", "derived_state", "entered_price"),
    *("executions", "funding_source_id", "initiator_type", "is_quantity_variable"),
    *("is_visible_to_user", "net_rounded_estimated_notional", "net_rounded_executed_notional"),
    *("placed_agent", "rounded_estimated_notional_with_estimated_fee"),
    *("rounded_executed_notional", "rounded_executed_notional_with_fee", "speculative"),
    *("state_group", "total_executed_notional", "monetization_model"),
)
# A crypto order's fees as Robinhood sends them, a list: the empty list every order read live
# carried, and a list with one synthetic element, since no fee element has been recorded.
SYNTHETIC_FEES: list[Any] = [{"synthetic_key": "synthetic value"}]
FEE_LISTS: list[Any] = [
    pytest.param([], id="empty"),
    pytest.param(SYNTHETIC_FEES, id="one-synthetic-element"),
]
# A history item that can't be told closed, with the error it raises: one that isn't an object,
# and one whose cancel_url is set but isn't text. The open-order reads build it, so it raises.
NOT_KNOWN_CLOSED: list[Any] = [
    pytest.param(
        "not an order",
        rf"^CryptoOrder: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
        id="not-an-object",
    ),
    pytest.param(
        {"id": ORDER_ID_C, "cancel_url": 5},
        rf"^CryptoOrder\.cancel_url: expected a string; {re.escape(ANSWER_CLAUSE)}$",
        id="cancel-url-not-text",
    ),
]


def order_url(order_id: str) -> str:
    return f"{NUMMUS}/orders/{order_id}/"


def order_cancel_url(order_id: str) -> str:
    return f"{NUMMUS}/orders/{order_id}/cancel/"


def order_execution(**overrides: Any) -> dict[str, Any]:
    """A synthetic element of an order's ``executions``; ``overrides`` replace or remove fields."""
    return edited(
        {
            "effective_price": "0.055555550000000000",
            "fee_ratio": "0.0000",
            "id": EXECUTION_ID,
            "notional": "0.56",
            "quantity": "10.000000000000000000",
            "timestamp": "2026-02-03T04:06:07.654321Z",
        },
        **overrides,
    )


def history_order(
    order_id: str, *, state: str = "filled", cancel_url: str | None = None, **overrides: Any
) -> dict[str, Any]:
    """A synthetic history entry: ``order_reply`` with history's fields; ``overrides`` win."""
    return order_reply(
        **{
            "id": order_id,
            "state": state,
            "cancel_url": cancel_url,
            "average_price": "0.055555550000000000",
            "fees": [],
            "last_transaction_at": "2026-02-03T04:06:07Z",
            "executions": [order_execution()],
            "total_executed_notional": "0.15",
            **overrides,
        }
    )


def open_order(order_id: str, **overrides: Any) -> dict[str, Any]:
    """A synthetic open order: confirmed, its ``cancel_url`` set to its own cancel URL."""
    return history_order(
        order_id, **{"state": "confirmed", "cancel_url": order_cancel_url(order_id), **overrides}
    )


def recorded_order() -> dict[str, Any]:
    """A filled order carrying every key the live order history has shown, with synthetic values.

    Each value has a JSON type and form a live order sent for its key: ``fees`` an empty list,
    ``executions`` one element, and ``null`` for each key only ever seen as ``null``.
    """
    return {
        "account_id": ACCOUNT_ID,
        "agent_display_name": None,
        "approval_id": None,
        "asset_trade_bonus": None,
        "average_price": "0.055555550000000000",
        "book_gain_loss": {"excludes_transfers": False, "gain_loss_amount": "0.01"},
        "cancel_url": None,
        "canceled_at": None,
        "canceled_quantity": None,
        "created_at": "2026-01-02T03:04:05.123456-05:00",
        "cumulative_quantity": "10.000000000000000000",
        "currency_code": "USD",
        "currency_pair_id": DOGE_PAIR_ID,
        "derived_state": "synthetic_derived_state",
        "display_estimated_price": None,
        "entered_amount": "0.56",
        "entered_price": "0.055555550000000000",
        "executions": [order_execution()],
        "fee_tier_impact": None,
        "fees": [],
        "funding_source_id": FUNDING_SOURCE_ID,
        "gain_loss": None,
        "id": ORDER_ID_A,
        "initiator_id": None,
        "initiator_type": "synthetic_initiator_type",
        "is_quantity_variable": False,
        "is_visible_to_user": True,
        "last_transaction_at": "2026-02-03T04:06:07Z",
        "limit_price": None,
        "monetization_model": "synthetic_monetization_model",
        "net_rounded_estimated_notional": "0.56",
        "net_rounded_executed_notional": "0.56",
        "placed_agent": "synthetic_placed_agent",
        "post_only": None,
        "price": "0.055555550000000000",
        "quantity": "10.000000000000000000",
        "quote_trade_bonus": None,
        "ref_id": REF_ID,
        "replaces_order_id": None,
        "rounded_estimated_notional_with_estimated_fee": "0.56",
        "rounded_executed_notional": "0.56",
        "rounded_executed_notional_with_fee": "0.56",
        "settlement_currency_id": None,
        "side": "buy",
        "speculative": False,
        "state": "filled",
        "state_group": "synthetic_state_group",
        "stop_price": None,
        "tax_lots_overview": None,
        "time_in_force": "gtc",
        "total_executed_notional": "0.56",
        "type": "limit",
        "updated_at": "2026-02-03T04:06:08Z",
    }
