"""The company reads' fixtures, copied from scrubbed captures of Robinhood's answers, and variants.

Every copy is byte for byte except ``get_fundamentals/001.json``, whose ``volume`` is
written ``"12222222.000000"``: the scrubber's fractional digits would fail the count rule.
Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic
variant never changes another case's. The variants keep the captured shapes and take
synthetic values only.
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
QUOTES = f"{API}/quotes/"
FUNDAMENTALS = f"{API}/fundamentals/"
HISTORICALS = f"{API}/quotes/historicals/"
EARNINGS = f"{API}/marketdata/earnings/"
# The fixtures' instrument, and a second and third, synthetic one.
AAPL_ID = "e5d2ebed-896c-53a6-8f94-8f4fa9072255"
AAPL_URL = f"{INSTRUMENTS}{AAPL_ID}/"
MSFT_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
MSFT_URL = f"{INSTRUMENTS}{MSFT_ID}/"
TSLA_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
TSLA_URL = f"{INSTRUMENTS}{TSLA_ID}/"
IDS = {"AAPL": AAPL_ID, "MSFT": MSFT_ID, "TSLA": TSLA_ID}
URLS = {"AAPL": AAPL_URL, "MSFT": MSFT_URL, "TSLA": TSLA_URL}

EMPTY_PAGE: dict[str, Any] = {"next": None, "previous": None, "results": []}

Request = tuple[str, str, dict[str, str]]


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def ratings_url(instrument_id: str = AAPL_ID) -> str:
    return f"{API}/midlands/ratings/{instrument_id}/"


def splits_url(instrument_id: str = AAPL_ID) -> str:
    return f"{API}/instruments/{instrument_id}/splits/"


def news_url(segment: str = "AAPL") -> str:
    return f"{API}/midlands/news/{segment}/"


def page(*records: dict[str, Any] | None, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the committed page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def results(*records: dict[str, Any] | None) -> dict[str, Any]:
    """A batched answer in the committed ``{"results": [...]}`` shape."""
    return {"results": list(records)}


def instrument_page(symbol: str = "AAPL") -> dict[str, Any]:
    """The committed ``instruments/?symbol=AAPL`` page, or a synthetic one for ``symbol``."""
    answer = load("get_ratings", 1)
    record = answer["results"][0]
    record.update(id=IDS[symbol], url=URLS[symbol], symbol=symbol)
    return answer


def quote(symbol: str = "AAPL") -> dict[str, Any]:
    """The committed AAPL quote, or a synthetic variant of it for ``symbol``."""
    record: dict[str, Any] = load("get_quotes")["results"][0]
    record.update(symbol=symbol, instrument=URLS[symbol], instrument_id=IDS[symbol])
    return record


def fundamentals(symbol: str = "AAPL", **fields: Any) -> dict[str, Any]:
    """The committed fundamentals record, or a synthetic variant for ``symbol``."""
    record: dict[str, Any] = load("get_fundamentals")["results"][0]
    record.update(instrument=URLS[symbol])
    record.update(fields)
    return record


def series(symbol: str = "AAPL", **fields: Any) -> dict[str, Any]:
    """The committed historicals entry, or a synthetic variant for ``symbol``."""
    record: dict[str, Any] = load("get_stock_historicals")["results"][0]
    record.update(
        symbol=symbol,
        instrument=URLS[symbol],
        quote=f"{QUOTES}{IDS[symbol]}/",
        InstrumentID=IDS[symbol],
    )
    record.update(fields)
    return record


def answer_instrument(http: HttpMock, symbol: str = "AAPL", **reply: Any) -> None:
    """Answer the ``instruments/?symbol=`` lookup; the committed page by default."""
    if "json" not in reply and "body" not in reply:
        reply["json"] = instrument_page(symbol) if symbol in IDS else EMPTY_PAGE
    http.get(INSTRUMENTS, query={"symbol": symbol}, **reply)


def answer_quotes(http: HttpMock, symbols: str, **reply: Any) -> None:
    http.get(QUOTES, query={"symbols": symbols}, **reply)


def sent(http: HttpMock) -> list[Request]:
    """Each request as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def lookup_request(symbol: str = "AAPL") -> Request:
    return ("GET", INSTRUMENTS, {"symbol": symbol})


def quotes_request(symbols: str) -> Request:
    return ("GET", QUOTES, {"symbols": symbols})


def fundamentals_request(symbols: str) -> Request:
    return ("GET", FUNDAMENTALS, {"symbols": symbols})


def no_log_records(caplog: pytest.LogCaptureFixture) -> bool:
    """Whether nothing was logged at WARNING or above, nor by a logger of the slot."""
    return not [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        or record.name.startswith("greenrobin_stocks._market_data")
    ]
