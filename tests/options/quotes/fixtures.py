"""The option market-data fixtures, copied byte for byte from ``specs/public-release/fixtures/``.

Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic variant
never changes another case's. Synthetic options, tickers and market-data entries keep the
committed shapes, with made-up ids.
"""

import json
import uuid
from pathlib import Path
from typing import Any, TypeAlias

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
MARKET_DATA = f"{API}/marketdata/options/"
# The fixtures' stock, its chain and the option the market-data fixtures name.
CHAIN_ID = "a50bba50-4c31-5da0-93db-f4b4d3781d5c"
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
OPTION_URL = f"{OPTION_INSTRUMENTS}{OPTION_ID}/"
EXPIRATION_OPTION_ID = "a79bd962-3527-5db9-85c4-f9684de78c47"
# The contract the committed option fixtures hold.
CONTRACT = ("2026-01-02", "122.5555", "call")
# Synthetic tickers' chains.
MSFT_CHAIN_ID = "9b2f1b4e-3a5c-4d6e-8f70-1a2b3c4d5e6f"
_NAMESPACE = uuid.UUID("6f1d2c3b-4a59-4e6f-8a7b-9c0d1e2f3a4b")


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def synthetic_id(n: int) -> str:
    """A made-up option id, the same for the same ``n``."""
    return str(uuid.uuid5(_NAMESPACE, f"option-{n}"))


def instrument_url(option_id: str) -> str:
    """An option's instrument URL, as Robinhood's records give it."""
    return f"{OPTION_INSTRUMENTS}{option_id}/"


def page(*records: Any, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the committed page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def instrument_page(symbol: str = "AAPL") -> dict[str, Any]:
    """The committed AAPL instrument page; for another ticker, a synthetic copy of it."""
    answer = load("get_option_market_data")
    if symbol != "AAPL":
        record = answer["results"][0]
        record.update(
            symbol=symbol,
            id=str(uuid.uuid5(_NAMESPACE, symbol)),
            tradable_chain_id=MSFT_CHAIN_ID,
        )
    return answer


def strike_options() -> list[dict[str, Any]]:
    """The sixteen options of the committed ``find_options_by_strike`` search."""
    return load("find_options_by_strike", 3)["results"]


def strike_entries() -> list[dict[str, Any]]:
    """The sixteen committed market-data entries of those options, in search order."""
    return [load("find_options_by_strike", n)["results"][0] for n in range(5, 36, 2)]


def committed_option() -> dict[str, Any]:
    """The committed option of ``CONTRACT``, as the search answers it."""
    return load("get_option_market_data", 2)["results"][0]


def committed_entry() -> dict[str, Any]:
    """The committed market-data entry of ``OPTION_ID``."""
    return load("get_option_market_data_by_id", 2)["results"][0]


def option(n: int, symbol: str = "AAPL", **changes: Any) -> dict[str, Any]:
    """A synthetic copy of the committed option with a new id, on ``symbol``'s chain."""
    record = committed_option()
    option_id = synthetic_id(n)
    record.update(id=option_id, url=instrument_url(option_id), chain_symbol=symbol)
    if symbol != "AAPL":
        record["chain_id"] = MSFT_CHAIN_ID
    record.update(changes)
    return record


def entry(option_id: str, **changes: Any) -> dict[str, Any]:
    """The committed market-data entry, made the entry of ``option_id``, then ``changes``."""
    record = committed_entry()
    record.update(instrument=instrument_url(option_id), instrument_id=option_id)
    record.update(changes)
    return record


def batch(*entries: Any) -> dict[str, Any]:
    """A market-data answer holding ``entries``, in the committed answer's shape."""
    return {"results": list(entries)}


def instruments_value(option_ids: list[str]) -> str:
    """The ``instruments`` value a market-data request for ``option_ids`` carries."""
    return ",".join(instrument_url(option_id) for option_id in option_ids)


def search_query(symbol: str = "AAPL", **filters: str) -> dict[str, str]:
    """The query of ``symbol``'s option search with ``filters``."""
    chain_id = CHAIN_ID if symbol == "AAPL" else MSFT_CHAIN_ID
    return {"chain_id": chain_id, "chain_symbol": symbol, "state": "active", **filters}


def answer_instrument(http: HttpMock, symbol: str = "AAPL", **reply: Any) -> None:
    """Answer ``symbol``'s instrument lookup, by default with its instrument page."""
    http.get(INSTRUMENTS, query={"symbol": symbol}, **(reply or {"json": instrument_page(symbol)}))


def answer_search(http: HttpMock, answer: Any, symbol: str = "AAPL", **filters: str) -> None:
    """Answer ``symbol``'s option search with ``filters``."""
    http.get(OPTION_INSTRUMENTS, query=search_query(symbol, **filters), json=answer)


def answer_market_data(http: HttpMock, option_ids: list[str], **reply: Any) -> None:
    """Answer the market-data request for ``option_ids``, by default with their entries."""
    if not reply:
        reply = {"json": batch(*(entry(option_id) for option_id in option_ids))}
    http.get(MARKET_DATA, query={"instruments": instruments_value(option_ids)}, **reply)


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


def market_data_requests(http: HttpMock) -> list[list[str]]:
    """Each market-data request's instrument URLs, in the order sent."""
    return [params["instruments"].split(",") for _, url, params in sent(http) if url == MARKET_DATA]


def assert_no_option_record_read(http: HttpMock) -> None:
    """No request reads an option record, ``options/instruments/<id>/`` (#74)."""
    for call in http.calls:
        path = call.request.url.path
        assert not (path.startswith("/options/instruments/") and path != "/options/instruments/")


def instrument_request(symbol: str = "AAPL") -> Sent:
    """The instrument lookup of ``symbol``."""
    return ("GET", INSTRUMENTS, {"symbol": symbol})


def search_request(symbol: str = "AAPL", **filters: str) -> Sent:
    """``symbol``'s option search with ``filters``."""
    return ("GET", OPTION_INSTRUMENTS, search_query(symbol, **filters))


def market_data_request(option_ids: list[str]) -> Sent:
    """The market-data request for ``option_ids``."""
    return ("GET", MARKET_DATA, {"instruments": instruments_value(option_ids)})
