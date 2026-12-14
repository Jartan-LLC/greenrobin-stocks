"""Payloads, registrations and synthetic values for the CSV export tests.

The order, instrument and pair payloads are copies of the committed fixtures under
``fixtures/``, with made-up ids, symbols and values put over theirs; the crypto orders are
synthetic, in the crypto order's form. The account listing the stock and option exports
read first is the selection tests' copied listing, renumbered. The URLs are written out here,
apart from the library's own, so a test pins the URL a call sends to.
"""

import copy
import csv
from pathlib import Path
from typing import Any

from tests.accounts.selection import support as selection
from tests.conftest import API, HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

ORDERS_URL = f"{API}/orders/"
OPTION_ORDERS_URL = f"{API}/options/orders/"
INSTRUMENTS_URL = f"{API}/instruments/"
CRYPTO_ORDERS_URL = "https://nummus.robinhood.com/orders/"
PAIRS_URL = "https://nummus.robinhood.com/currency_pairs/"
CRYPTO_ACCOUNTS_URL = "https://nummus.robinhood.com/accounts/"

# A synthetic account number, planted for the account filter and the leak check.
ACCOUNT = "987650001"
# A synthetic account number holding letters, for the letter-case comparison.
ACCOUNT_LETTERS = "5QR90001"

# The account listing's request, as ``requested`` writes it.
LISTING = f"GET {selection.ACCOUNTS}?default_to_all_accounts=true&include_multiple_individual=true"

BTC_PAIR = "b7c00000-0000-4000-8000-000000000001"
ETH_PAIR = "e7400000-0000-4000-8000-000000000002"

CRYPTO_HEADER = ["symbol", "date", "order_type", "side", "fees", "quantity", "average_price"]
STOCK_HEADER = [*CRYPTO_HEADER, "account_number"]
OPTION_HEADER = [
    "chain_symbol",
    "expiration_date",
    "strike_price",
    "option_type",
    "side",
    "order_created_at",
    "direction",
    "order_quantity",
    "order_type",
    "opening_strategy",
    "closing_strategy",
    "price",
    "processed_quantity",
    "account_number",
]

# A field set to REMOVED is left out of the payload.
REMOVED: Any = object()


def load(name: str, number: int = 1) -> Any:
    """The committed fixture ``<name>/<number>.json``, parsed anew on each call."""
    return read_fixture(FIXTURES / name / f"{number:03d}.json")


def _apply(item: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    for key, value in overrides.items():
        if value is REMOVED:
            item.pop(key, None)
        else:
            item[key] = value
    return item


# The account every committed order names, read from the fixtures: the listing's default here.
RECORDED_ACCOUNT: str = load("get_all_stock_orders")["results"][0]["account"].split("/")[-2]
# The orders read of the default account, the committed orders' account.
DEFAULT_QUERY = {"account_numbers": RECORDED_ACCOUNT}


def account_url(number: str) -> str:
    """The URL Robinhood names account ``number`` by in a stock order's ``account``."""
    return f"{API}/accounts/{number}/"


def answer_listing(http: HttpMock, *numbers: str) -> None:
    """Answer the account listing with one entry per number, the first marked as the default.

    With no number, the committed orders' account alone is listed.
    """
    default, other, _ = selection.entries()
    entries = [
        selection.renumbered(default if index == 0 else other, number)
        for index, number in enumerate(numbers or (RECORDED_ACCOUNT,))
    ]
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json=selection.page(*entries))


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    """A page in the committed list shape."""
    return {"next": next_link, "previous": None, "results": results}


def register_pages(
    http: HttpMock, url: str, *pages: list[Any], query: dict[str, str] | None = None
) -> None:
    """Register a list's pages at ``url``, each page's ``next`` linking to the following one.

    The first page answers ``query`` (none when ``None``); page ``n`` after it answers
    ``?cursor=<n>``.
    """
    for index, results in enumerate(pages, start=1):
        following = f"{url}?cursor={index + 1}" if index < len(pages) else None
        asked = (query or {}) if index == 1 else {"cursor": str(index)}
        http.get(url, query=asked, json=page(results, following))


# Stock orders


def instrument_id(number: int) -> str:
    """A synthetic instrument id, lower-case as Robinhood sends them."""
    return f"1a500000-0000-4000-8000-{number:012d}"


def instrument_url(identifier: str) -> str:
    """An instrument's URL, as an order's ``instrument`` field holds it."""
    return f"{INSTRUMENTS_URL}{identifier}/"


def execution(**overrides: Any) -> dict[str, Any]:
    """The committed order's first fill, with any field overridden or ``REMOVED``."""
    item: dict[str, Any] = copy.deepcopy(
        load("get_all_stock_orders")["results"][0]["executions"][0]
    )
    return _apply(item, overrides)


def stock_order(
    number: int,
    *,
    state: str = "filled",
    on_instrument: int = 1,
    executions: list[dict[str, Any]] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """The committed first order with a synthetic id, state, instrument and fields.

    Args:
        number: Tells the order apart; its ``id`` and ``average_price`` follow it.
        state: Its ``state``.
        on_instrument: The number of its instrument; ``instrument_id`` and ``instrument``
            follow it.
        executions: Its fills; one copy of the committed fill when ``None``; ``REMOVED``
            leaves the key out.
        **overrides: Fields to set; ``REMOVED`` leaves one out.
    """
    item: dict[str, Any] = copy.deepcopy(load("get_all_stock_orders")["results"][0])
    item["id"] = f"0dd00000-0000-4000-8000-{number:012d}"
    item["state"] = state
    item["cancel"] = None
    item["average_price"] = f"{number}.10000000"
    item["instrument_id"] = instrument_id(on_instrument)
    item["instrument"] = instrument_url(instrument_id(on_instrument))
    item["executions"] = [execution()] if executions is None else executions
    return _apply(
        item, {"executions": executions, **overrides} if executions is REMOVED else overrides
    )


def instrument_record(identifier: str, symbol: str | None, **overrides: Any) -> dict[str, Any]:
    """The committed instrument record with ``id``, ``url`` and ``symbol`` replaced."""
    item: dict[str, Any] = load("get_symbol_by_url")
    item["id"] = identifier
    item["url"] = instrument_url(identifier)
    item["symbol"] = symbol
    return _apply(item, overrides)


def register_instruments(http: HttpMock, ids: list[str], *pages: list[Any]) -> None:
    """Register the batched ``instruments/?ids=`` read of ``ids``, in pages of records."""
    register_pages(http, INSTRUMENTS_URL, *pages, query={"ids": ",".join(ids)})


def register_committed_history(http: HttpMock) -> None:
    """Register the listing and the committed two-page stock history of its default account."""
    first = load("get_all_stock_orders", 1)
    answer_listing(http)
    http.get(ORDERS_URL, query={"account_numbers": RECORDED_ACCOUNT}, json=first)
    http.get(first["next"], json=load("get_all_stock_orders", 2))


def committed_stock_orders() -> list[dict[str, Any]]:
    """The orders of the committed two-page stock history, in order."""
    return load("get_all_stock_orders", 1)["results"] + load("get_all_stock_orders", 2)["results"]


# Option orders


def option_leg(**overrides: Any) -> dict[str, Any]:
    """The committed option order's leg, with any field overridden or ``REMOVED``."""
    item: dict[str, Any] = copy.deepcopy(load("get_all_option_orders")["results"][0]["legs"][0])
    return _apply(item, overrides)


def option_order(
    number: int,
    *,
    state: str = "filled",
    legs: list[dict[str, Any]] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """The committed option order with a synthetic id, chain symbol, state and legs."""
    item: dict[str, Any] = copy.deepcopy(load("get_all_option_orders")["results"][0])
    item["id"] = f"0e700000-0000-4000-8000-{number:012d}"
    item["chain_symbol"] = f"SYN{number}"
    item["state"] = state
    item["legs"] = [option_leg()] if legs is None else legs
    return _apply(item, overrides)


# Crypto orders and pairs


def crypto_order(
    number: int,
    *,
    state: str = "filled",
    pair: str = BTC_PAIR,
    **overrides: Any,
) -> dict[str, Any]:
    """A synthetic crypto history entry in the crypto order's form, ``cancel_url`` null."""
    item: dict[str, Any] = {
        "id": f"0c700000-0000-4000-8000-{number:012d}",
        "ref_id": f"0c7f0000-0000-4000-8000-{number:012d}",
        "account_id": "0ac00000-0000-4000-8000-000000000001",
        "currency_pair_id": pair,
        "side": "buy",
        "type": "market",
        "state": state,
        "time_in_force": "gtc",
        "price": "1.010000000000000000",
        "quantity": f"0.{number:03d}000000000000000",
        "cumulative_quantity": f"0.{number:03d}000000000000000",
        "created_at": "2026-01-02T03:04:05.123456-05:00",
        "updated_at": "2026-02-03T04:05:06Z",
        "cancel_url": None,
        "average_price": "1.055555550000000000",
        "fees": [],
        "last_transaction_at": f"2026-02-03T04:06:{number:02d}Z",
    }
    return _apply(item, overrides)


def currency_pair(
    identifier: str, asset: Any, quote: Any, symbol: str, **overrides: Any
) -> dict[str, Any]:
    """The committed first pair with its ``id``, codes and ``symbol`` replaced.

    ``asset`` or ``quote`` set to ``None`` sends that currency as ``null``; ``REMOVED``
    leaves its ``code`` out.
    """
    item: dict[str, Any] = copy.deepcopy(load("get_crypto_currency_pairs")["results"][0])
    item["id"] = identifier
    item["symbol"] = symbol
    for key, code in (("asset_currency", asset), ("quote_currency", quote)):
        if code is None:
            item[key] = None
        elif code is REMOVED:
            item[key].pop("code")
        else:
            item[key]["code"] = code
    return _apply(item, overrides)


def btc_pair() -> dict[str, Any]:
    """A pair with asset code ``BTC``, quote code ``USD`` and its own symbol ``BTC-USD``."""
    return currency_pair(BTC_PAIR, "BTC", "USD", "BTC-USD")


# Reading what was sent and written


def requested(http: HttpMock) -> list[str]:
    """Every request the mock received, as ``METHOD URL``, in order."""
    return [f"{call.request.method} {call.request.url}" for call in http.calls]


def query_of(http: HttpMock, index: int) -> dict[str, str]:
    """The query of the ``index``-th request the mock received."""
    return dict(http.calls[index].request.url.params)


def read_csv(path: Path) -> list[list[str]]:
    """The CSV at ``path``, read back with ``csv.reader``."""
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.reader(file))


def files_under(root: Path) -> list[str]:
    """Every file and directory under ``root``, as sorted POSIX paths relative to it."""
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def register_crypto_account(http: HttpMock) -> None:
    """Answer the crypto account listing, which the crypto export reads first, with one account."""
    http.get(
        CRYPTO_ACCOUNTS_URL,
        query={},
        json=page([{"id": "acc00000-0000-4000-8000-000000000003"}]),
    )
