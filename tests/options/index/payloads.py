"""Synthetic index payloads, and the copied fixtures they are built from.

No captured fixture holds an index record, an index chain or an index option search, so
these builders make them with made-up values only, in the shapes pyhood's client reads
(https://github.com/jamestford/pyhood, ``pyhood/client.py`` and ``pyhood/urls.py``), not
checked against a capture: an ``indexes/`` page wrapping one record, an
``options/chains/?ids=`` page wrapping one chain of the captured chain's shape, option
search pages of the captured search page's shape, and market-data entries of the captured
entry's shape. The copies under ``fixtures/`` are byte for byte scrubbed captures of
Robinhood's answers; each ``load`` parses the file afresh, so a case that edits its copy
never changes another case's.
"""

import json
import uuid
from pathlib import Path
from typing import Any, TypeAlias

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INDEXES = f"{API}/indexes/"
INSTRUMENTS = f"{API}/instruments/"
OPTION_CHAINS = f"{API}/options/chains/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
MARKET_DATA = f"{API}/marketdata/options/"

INDEX_SYMBOLS = ("SPX", "NDX", "VIX", "RUT", "XSP")
# The captured AAPL instrument's chain.
AAPL_CHAIN_ID = "a50bba50-4c31-5da0-93db-f4b4d3781d5c"
# The contract the one-option cases ask for.
CONTRACT = ("2026-01-02", "6000", "call")
CONTRACT_FILTERS = {"expiration_dates": "2026-01-02", "strike_price": "6000", "type": "call"}

_NAMESPACE = uuid.UUID("3c2b1a09-8f7e-4d6c-9b5a-4f3e2d1c0b9a")


def synthetic_id(name: str) -> str:
    """A made-up id, the same for the same ``name``."""
    return str(uuid.uuid5(_NAMESPACE, name))


# Two chains of SPX: its own and a daily one, and a third for the ambiguous cases.
CHAIN_A = synthetic_id("chain A")
CHAIN_B = synthetic_id("chain B")
CHAIN_C = synthetic_id("chain C")


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def page(*records: Any, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the captured page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def index_record(symbol: str, chain_ids: list[str], **overrides: Any) -> dict[str, Any]:
    """An index record listing ``chain_ids``, then ``overrides``."""
    record: dict[str, Any] = {
        "id": synthetic_id(f"{symbol} index"),
        "symbol": symbol,
        "tradable_chain_ids": list(chain_ids),
    }
    record.update(overrides)
    return record


def index_page(symbol: str, chain_ids: list[str], **overrides: Any) -> dict[str, Any]:
    """The ``indexes/?symbol=`` page holding one record for ``symbol``."""
    return page(index_record(symbol, chain_ids, **overrides))


def chain_record(chain_id: str, symbol: str) -> dict[str, Any]:
    """The captured chain record with ``id`` and ``symbol`` replaced."""
    record = load("get_chains", 2)
    record.update(id=chain_id.lower(), symbol=symbol)
    return record


def chain_page(chain_id: str, symbol: str) -> dict[str, Any]:
    """The ``options/chains/?ids=`` page holding one chain."""
    return page(chain_record(chain_id, symbol))


def option_record(chain_id: str, chain_symbol: str, name: str, /, **changes: Any) -> dict[str, Any]:
    """The captured search result made an option of ``chain_id`` with a new id, then ``changes``.

    By default it is the call of ``CONTRACT`` on that chain.
    """
    record = load("find_tradable_options", 3)["results"][0]
    option_id = synthetic_id(name)
    record.update(
        id=option_id,
        url=f"{OPTION_INSTRUMENTS}{option_id}/",
        chain_id=chain_id.lower(),
        chain_symbol=chain_symbol,
        expiration_date=CONTRACT[0],
        strike_price="6000.0000",
        type=CONTRACT[2],
    )
    record.update(changes)
    return record


def market_entry(option_id: str, **changes: Any) -> dict[str, Any]:
    """The captured market-data entry made the entry of ``option_id``, then ``changes``."""
    record = load("get_option_market_data_by_id", 2)["results"][0]
    record.update(instrument=f"{OPTION_INSTRUMENTS}{option_id}/", instrument_id=option_id)
    record.update(changes)
    return record


def aapl_instrument_page() -> dict[str, Any]:
    """The captured ``instruments/?symbol=AAPL`` page, its chain id set."""
    return load("get_chains")


def search_query(chain_id: str, chain_symbol: str, **filters: str) -> dict[str, str]:
    """The query of one chain's option search."""
    return {"chain_id": chain_id, "chain_symbol": chain_symbol, "state": "active", **filters}


def answer_index(http: HttpMock, symbol: str, chain_ids: list[str], **overrides: Any) -> None:
    """Answer ``indexes/?symbol=<symbol>`` with one record listing ``chain_ids``."""
    http.get(INDEXES, query={"symbol": symbol}, json=index_page(symbol, chain_ids, **overrides))


def answer_chain(http: HttpMock, chain_id: str, symbol: str) -> None:
    """Answer ``options/chains/?ids=<chain_id>`` with that chain, of ``symbol``."""
    http.get(OPTION_CHAINS, query={"ids": chain_id}, json=chain_page(chain_id, symbol))


def answer_chains(http: HttpMock, index: str, chains: list[tuple[str, str]]) -> None:
    """Answer ``index``'s record listing ``chains`` (id, symbol), and each chain's read."""
    answer_index(http, index, [chain_id for chain_id, _ in chains])
    for chain_id, symbol in chains:
        answer_chain(http, chain_id, symbol)


def answer_search(
    http: HttpMock, chain_id: str, chain_symbol: str, *options: Any, **filters: str
) -> None:
    """Answer one chain's option search with a page of ``options``."""
    http.get(
        OPTION_INSTRUMENTS,
        query=search_query(chain_id, chain_symbol, **filters),
        json=page(*options),
    )


def answer_aapl(http: HttpMock, *options: Any, **filters: str) -> None:
    """Answer AAPL's instrument lookup with the captured page, and its search."""
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=aapl_instrument_page())
    answer_search(http, AAPL_CHAIN_ID, "AAPL", *options, **filters)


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


def index_request(symbol: str) -> Sent:
    """The index record read of ``symbol``."""
    return ("GET", INDEXES, {"symbol": symbol})


def chain_request(chain_id: str) -> Sent:
    """The read of one listed chain."""
    return ("GET", OPTION_CHAINS, {"ids": chain_id})


def search_request(chain_id: str, chain_symbol: str, **filters: str) -> Sent:
    """One chain's option search."""
    return ("GET", OPTION_INSTRUMENTS, search_query(chain_id, chain_symbol, **filters))


def paths(http: HttpMock) -> list[str]:
    """Each request's URL without its query."""
    return [url for _, url, _ in sent(http)]
