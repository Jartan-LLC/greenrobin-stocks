"""Payloads, registrations and checks for the crypto read tests.

The payloads are copies of the committed fixtures under ``tests/crypto/fixtures/``, and
synthetic ones in their shape, with made-up ids and values: no fixture holds a crypto
account or a position, nor a BTC or DOGE pair. The URLs are written out here, apart from
the library's own, so a test pins the URL a read sends to.
"""

import copy
import json
import logging
from collections.abc import Callable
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
from tests.conftest import API, NUMMUS, HttpMock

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

# How a request can fail, as AC-001-1c, AC-001-2c and AC-002-2b name them: an HTTP error,
# a timeout, a transport error or a malformed body. No status the request path retries.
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
    return json.loads((FIXTURES / function / f"{number}.json").read_text())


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
    """The fixture's pairs page, with ``extra`` pairs after its nine."""
    result = fixture("get_crypto_currency_pairs")
    result["results"].extend(extra)
    return result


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
