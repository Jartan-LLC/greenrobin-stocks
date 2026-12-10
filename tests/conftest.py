"""The suite's httpx2 mock, and fake Robinhood endpoints registered on it.

``HttpMock`` stands in for httpx2's default transports (the root conftest installs it
for every unit test and doctest), so no request reaches the network. Each fixture below
registers one family of read endpoints with fixed, made-up data, so a test of a function
that sends a POST registers only that POST and asserts on it. The fixtures at the end build
the documentation pages that tests in several packages check, once per run, on first use.

This file imports no ``greenrobin_stocks`` module.
"""

import json
import re
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx2
import pytest

from tests.client.test_reference_page import DOCS, NO_DOCS, WITHOUT_DOCS, build_page, sections

# The harness's fixtures, for every test under tests/: pytest finds a conftest's fixtures
# among its attributes, and the redundant alias marks each import as a re-export, so pyright
# doesn't report it unused.
from tests.harness import client as client  # noqa: PLC0414
from tests.harness import harness_clients as harness_clients  # noqa: PLC0414
from tests.harness import harness_run as harness_run  # noqa: PLC0414
from tests.harness import logged_out_client as logged_out_client  # noqa: PLC0414

API = "https://api.robinhood.com"
NUMMUS = "https://nummus.robinhood.com"

SYMBOL = "AAPL"
INSTRUMENT_ID = "11111111-1111-4111-8111-111111111111"
INSTRUMENT_URL = f"{API}/instruments/{INSTRUMENT_ID}/"
CHAIN_ID = "22222222-2222-4222-8222-222222222222"
ACCOUNT_NUMBER = "5QR00000"
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT_NUMBER}/"
QUOTE = {
    "symbol": SYMBOL,
    "ask_price": "150.123456",
    "bid_price": "149.876543",
    "last_trade_price": "150.000000",
    "last_extended_hours_trade_price": None,
}

CRYPTO_SYMBOL = "BTC"
CRYPTO_PAIR_ID = "33333333-3333-4333-8333-333333333333"
CRYPTO_ACCOUNT_ID = "44444444-4444-4444-8444-444444444444"
CRYPTO_QUOTE = {"ask_price": "60000.129", "bid_price": "59999.871", "id": CRYPTO_PAIR_ID}

EXPIRATION = "2026-12-18"
OPTION_ID = "55555555-5555-4555-8555-555555555555"
PUT_OPTION_ID = "66666666-6666-4666-8666-666666666666"

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class Call:
    """One request the mock received, as sent, with the reply it gave."""

    request: httpx2.Request
    response: httpx2.Response | BaseException


_NO_JSON: Any = object()


def _without_query(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path or '/'}"


def _query_of(url: str) -> dict[str, str | list[str]]:
    # Blank values are kept, so a pair sent as ``key=`` never matches a query without it.
    query: dict[str, str | list[str]] = {}
    for key, value in parse_qsl(urlsplit(url).query, keep_blank_values=True):
        if key not in query:
            query[key] = value
        else:
            previous = query[key]
            query[key] = [*previous, value] if isinstance(previous, list) else [previous, value]
    return query


def _expected_query(query: Mapping[str, Any]) -> dict[str, str | list[str]]:
    return {
        key: [str(v) for v in cast("list[Any]", value)] if isinstance(value, list) else str(value)
        for key, value in query.items()
    }


@dataclass
class _Reply:
    method: str
    url: str
    query: dict[str, str | list[str]] | None
    json: Any
    body: str | bytes | BaseException | None
    status: int
    headers: Mapping[str, str] | None
    used: int = 0

    def matches(self, request: httpx2.Request) -> bool:
        url = str(request.url)
        return (
            request.method == self.method
            and _without_query(url) == self.url
            and (self.query is None or _query_of(url) == self.query)
        )

    def answer(self) -> httpx2.Response | BaseException:
        if isinstance(self.body, BaseException):
            return self.body
        headers = dict(self.headers or {})
        if self.json is not _NO_JSON:
            return httpx2.Response(self.status, json=self.json, headers=headers)
        if not any(name.lower() == "content-type" for name in headers):
            headers["Content-Type"] = "text/plain"
        body = self.body.encode() if isinstance(self.body, str) else self.body or b""
        return httpx2.Response(self.status, content=body, headers=headers)


class HttpMock:
    """Answers httpx2 requests from registered replies and records every request.

    A request matches a registration by method and by URL without its query; a
    registration with ``query=``, or with a query in its URL, matches only that exact
    query. When several registrations match, the first answers and is dropped, or, if it
    has answered before, it is dropped and the next one answers, so they answer in
    registration order and the last repeats. A request nothing matches is recorded, listed
    by ``unmatched()``, and answered by raising ``httpx2.ConnectError``.
    Matching and recording hold one lock, so threads may share the mock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._replies: list[_Reply] = []
        self._unmatched: list[str] = []
        self.calls: list[Call] = []

    def add(  # noqa: PLR0913 -- each reply setting is its own registration keyword
        self,
        method: str,
        url: str,
        *,
        query: Mapping[str, Any] | None = None,
        json: Any = _NO_JSON,
        body: str | bytes | BaseException | None = None,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Register a reply: a JSON body, a raw body, or an exception the transport raises."""
        if query is None and urlsplit(url).query:
            expected = _query_of(url)
        else:
            expected = None if query is None else _expected_query(query)
        reply = _Reply(method, _without_query(url), expected, json, body, status, headers)
        with self._lock:
            self._replies.append(reply)

    def get(self, url: str, **reply: Any) -> None:
        """Register a reply to a GET of ``url``."""
        self.add("GET", url, **reply)

    def post(self, url: str, **reply: Any) -> None:
        """Register a reply to a POST to ``url``."""
        self.add("POST", url, **reply)

    def delete(self, url: str, **reply: Any) -> None:
        """Register a reply to a DELETE of ``url``."""
        self.add("DELETE", url, **reply)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer one request; usable as an ``httpx2.MockTransport`` handler."""
        request.read()
        with self._lock:
            reply = self._choose(request)
            if reply is None:
                answer: httpx2.Response | BaseException = httpx2.ConnectError(
                    f"unmocked request: {request.method} {request.url}", request=request
                )
                self._unmatched.append(f"{request.method} {request.url}")
            else:
                reply.used += 1
                answer = reply.answer()
            self.calls.append(Call(request, answer))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def _choose(self, request: httpx2.Request) -> _Reply | None:
        matching = [reply for reply in self._replies if reply.matches(request)]
        if len(matching) < 2:
            return matching[0] if matching else None
        first, following = matching[:2]
        self._replies.remove(first)
        return following if first.used else first

    def unmatched(self) -> list[str]:
        """Every request no registration matched, as ``METHOD URL``, in order."""
        with self._lock:
            return list(self._unmatched)

    def reset(self) -> None:
        """Forget every registration and record."""
        with self._lock:
            self._replies.clear()
            self._unmatched.clear()
            self.calls.clear()


def fail_on_unmatched(mock: HttpMock) -> None:
    """Fail the running test if the mock received any request it had no reply for.

    Package code may catch the ``ConnectError`` an unmocked request raises, so the
    request is failed here instead of passing silently.
    """
    unmatched = mock.unmatched()
    if unmatched:
        pytest.fail("unmocked request(s): " + ", ".join(unmatched), pytrace=False)


def sent(call: Call) -> tuple[str, str, Any]:
    """Return a recorded call's method, URL and body (JSON or form, decoded; None if empty).

    The body's content tells the two apart, not its Content-Type header, which the
    package doesn't always match to the body.
    """
    req = call.request
    url = str(req.url)
    if not req.content:
        return req.method, url, None
    try:
        return req.method, url, json.loads(req.content)
    except ValueError:
        return req.method, url, dict(parse_qsl(req.content.decode()))


def posts(http: HttpMock) -> list[tuple[str, str, Any]]:
    """Every POST the test sent, decoded, in order."""
    return [sent(c) for c in http.calls if c.request.method == "POST"]


@pytest.fixture
def stock_api(http: HttpMock) -> None:
    """Quotes, the instrument and the default account for ``SYMBOL``."""
    http.get(
        f"{API}/quotes/",
        query={"symbols": SYMBOL},
        json={"results": [QUOTE]},
    )
    http.get(
        f"{API}/instruments/",
        query={"symbol": SYMBOL},
        json={
            "results": [
                {
                    "id": INSTRUMENT_ID,
                    "url": INSTRUMENT_URL,
                    "symbol": SYMBOL,
                    "tradable_chain_id": CHAIN_ID,
                }
            ]
        },
    )
    http.get(
        f"{API}/accounts/",
        query={"default_to_all_accounts": "true"},
        json={"results": [{"url": ACCOUNT_URL, "account_number": ACCOUNT_NUMBER}]},
    )


@pytest.fixture
def crypto_api(http: HttpMock) -> None:
    """The BTC currency pair, its quote and the crypto account."""
    http.get(
        f"{NUMMUS}/currency_pairs/",
        json={
            "results": [
                {
                    "id": CRYPTO_PAIR_ID,
                    "asset_currency": {"code": CRYPTO_SYMBOL},
                    "symbol": "BTC-USD",
                }
            ]
        },
    )
    http.get(f"{API}/marketdata/forex/quotes/{CRYPTO_PAIR_ID}/", json=CRYPTO_QUOTE)
    http.get(f"{NUMMUS}/accounts/", json={"results": [{"id": CRYPTO_ACCOUNT_ID}]})


@pytest.fixture
def option_api(http: HttpMock, stock_api: None) -> None:
    """``SYMBOL``'s chain (through its instrument) and one option instrument per call/put."""
    for option_type, option_id in (("call", OPTION_ID), ("put", PUT_OPTION_ID)):
        http.get(
            f"{API}/options/instruments/",
            query={
                "chain_id": CHAIN_ID,
                "expiration_dates": EXPIRATION,
                "strike_price": "200",
                "type": option_type,
                "state": "active",
            },
            json={"results": [{"id": option_id, "expiration_date": EXPIRATION}], "next": None},
        )


@pytest.fixture(scope="session")
def reference_page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The reference page's sections, each documented object's name mapped to its section."""
    return sections(build_page(tmp_path_factory.mktemp("reference"), "greenrobin_stocks"))


@pytest.fixture(scope="session")
def site_html(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The output directory of the docs site, built as HTML with warnings as errors."""
    if WITHOUT_DOCS:
        pytest.skip(NO_DOCS)
    out = tmp_path_factory.mktemp("site")
    result = subprocess.run(  # noqa: S603 -- runs this interpreter's Sphinx on docs/
        [sys.executable, "-m", "sphinx", "-W", "-q", "-b", "html", str(DOCS), str(out)],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr
    return out
