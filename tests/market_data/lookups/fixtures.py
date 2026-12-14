"""The lookups' fixtures, copied byte for byte from scrubbed captures of Robinhood's answers.

A directory whose captured name holds a colon is copied with a hyphen in its place, so the
tree checks out on Windows. Each ``load`` parses the file afresh, so a case that edits its
copy into a synthetic variant never changes another case's.
"""

from pathlib import Path
from typing import Any

from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
QUOTES = f"{API}/quotes/"
# The fixtures' instrument, and a second, synthetic one.
AAPL_ID = "e5d2ebed-896c-53a6-8f94-8f4fa9072255"
AAPL_URL = f"{INSTRUMENTS}{AAPL_ID}/"
MSFT_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
MSFT_URL = f"{INSTRUMENTS}{MSFT_ID}/"
# An id no record has.
MISSING_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"

EMPTY_PAGE: dict[str, Any] = {"next": None, "previous": None, "results": []}

Request = tuple[str, str, dict[str, str]]


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def instrument_page() -> dict[str, Any]:
    """The committed ``instruments/?symbol=AAPL`` page."""
    return load("get_instruments_by_symbols")


def aapl() -> dict[str, Any]:
    """The committed AAPL instrument record."""
    return load("get_instrument_by_url")


def msft() -> dict[str, Any]:
    """A synthetic variant of the AAPL record, for a second symbol."""
    record = aapl()
    record.update(
        id=MSFT_ID,
        url=MSFT_URL,
        symbol="MSFT",
        simple_name="yyyyy",
        name="yyyyyyyyyyyyyyyyyyyyy",
        tradable_chain_id="9b2f1b4e-3a5c-4d6e-8f70-1a2b3c4d5e6f",
    )
    return record


def page(*records: dict[str, Any] | None, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the committed page shape."""
    return {"next": link, "previous": None, "results": list(records)}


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


def quotes_request(symbols: str) -> Request:
    return ("GET", QUOTES, {"symbols": symbols})
