"""The option lookups' fixtures, copied byte for byte from scrubbed captures of Robinhood's answers.

A directory whose captured name holds a colon is copied with a hyphen in its place, so the
tree checks out on Windows. Each ``load`` parses the file afresh, so a case that edits its
copy into a synthetic variant never changes another case's.
"""

from pathlib import Path
from typing import Any, TypeAlias

from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
OPTION_CHAINS = f"{API}/options/chains/"
# The fixtures' stock instrument, its chain, and its options.
AAPL_ID = "e5d2ebed-896c-53a6-8f94-8f4fa9072255"
CHAIN_ID = "a50bba50-4c31-5da0-93db-f4b4d3781d5c"
CHAIN_URL = f"{OPTION_CHAINS}{CHAIN_ID}/"
UNDERLYING_ID = "2f5d68c1-dd4e-5545-9f89-3c66a326b5e4"
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
OPTION_URL = f"{OPTION_INSTRUMENTS}{OPTION_ID}/"
SEARCH_OPTION_ID = "a79bd962-3527-5db9-85c4-f9684de78c47"
# A synthetic second option, chain and page link.
OTHER_OPTION_ID = "0b6b3f7e-2a44-4c1d-9e3a-5f6a7b8c9d0e"
OTHER_CHAIN_ID = "9b2f1b4e-3a5c-4d6e-8f70-1a2b3c4d5e6f"
PAGE_2 = f"{OPTION_INSTRUMENTS}?cursor=c2"

# The contract the captured option fixtures hold.
CONTRACT = ("2026-01-02", "122.5555", "call")
# The query a search for that contract sends.
CONTRACT_QUERY = {
    "chain_id": CHAIN_ID,
    "chain_symbol": "AAPL",
    "state": "active",
    "expiration_dates": "2026-01-02",
    "strike_price": "122.5555",
    "type": "call",
}
SEARCH_QUERY = {"chain_id": CHAIN_ID, "chain_symbol": "AAPL", "state": "active"}


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def empty_page() -> dict[str, Any]:
    """The captured empty page, ``index:get_chains:SPX/001.json``."""
    return load("index-get_chains-SPX")


def instrument_page() -> dict[str, Any]:
    """The captured ``instruments/?symbol=AAPL`` page, its chain id set."""
    return load("get_chains")


def chain() -> dict[str, Any]:
    """The captured AAPL chain record."""
    return load("get_chains", 2)


def option() -> dict[str, Any]:
    """The captured option record, read by id."""
    return load("get_option_instrument_data_by_id")


def option_page() -> dict[str, Any]:
    """The captured one-result option search page for ``CONTRACT``."""
    return load("get_option_instrument_data", 2)


def search_page() -> dict[str, Any]:
    """The captured one-result page of ``find_tradable_options``."""
    return load("find_tradable_options", 3)


def other_option(**changes: Any) -> dict[str, Any]:
    """A synthetic copy of the captured option with a new id and URL, then ``changes``."""
    record = option()
    record.update(id=OTHER_OPTION_ID, url=f"{OPTION_INSTRUMENTS}{OTHER_OPTION_ID}/")
    record.update(changes)
    return record


def page(*records: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the captured page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def answer_instrument(http: HttpMock, json: Any = None, **reply: Any) -> None:
    """Answer the ``instruments/?symbol=AAPL`` lookup, by default with the captured page."""
    if not reply:
        reply = {"json": instrument_page() if json is None else json}
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, **reply)


# One request as (method, URL without its query, query parameters).
Sent: TypeAlias = tuple[str, str, dict[str, str]]


def sent(http: HttpMock) -> list[Sent]:
    """Each request as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


INSTRUMENT_REQUEST: Sent = ("GET", INSTRUMENTS, {"symbol": "AAPL"})
CHAIN_REQUEST: Sent = ("GET", CHAIN_URL, {})
