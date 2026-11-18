"""The option positions' and historicals' fixtures, copied byte for byte from ``specs/public-release/fixtures/``.

Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic
variant never changes another case's. The committed positions carry one scrubbed account
number; ``ACCOUNT_A`` and ``ACCOUNT_B`` are synthetic numbers of the same nine-digit form.
"""

import json
from pathlib import Path
from typing import Any, TypeAlias

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
POSITIONS = f"{API}/options/positions/"
AGGREGATES = f"{API}/options/aggregate_positions/"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
HISTORICALS = f"{API}/marketdata/options/historicals/"
# The option the committed history fixtures find, and its history URL.
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
HISTORY_URL = f"{HISTORICALS}{OPTION_ID}/"
CONTRACT = ("2026-01-02", "122.5555", "call")
# Synthetic account numbers, of the committed nine-digit form.
ACCOUNT_A = "511111111"
ACCOUNT_B = "522222222"
DEFAULT_HISTORY_QUERY = {"interval": "hour", "span": "week", "bounds": "regular"}


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def positions_page() -> dict[str, Any]:
    """The committed page of four option positions."""
    return load("get_all_option_positions")


def aggregates_page() -> dict[str, Any]:
    """The committed page of two strategies, one leg each."""
    return load("get_aggregate_positions")


def empty_page() -> dict[str, Any]:
    """The committed empty page of the open positions read."""
    return load("get_open_option_positions")


def history() -> dict[str, Any]:
    """The committed history answer, one data point."""
    return load("get_option_historicals", 3)


def page(*records: Any, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the committed page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def nonzero_position() -> dict[str, Any]:
    """A synthetic copy of the first committed position, with a quantity of one."""
    record = positions_page()["results"][0]
    record.update(quantity="1.0000", intraday_quantity="1.0000")
    return record


def answer_lookup(http: HttpMock) -> None:
    """Answer the lookup by contract with the committed instrument page and option search."""
    http.get(INSTRUMENTS, json=load("get_option_historicals", 1))
    http.get(OPTION_INSTRUMENTS, json=load("get_option_historicals", 2))


def answer_history(http: HttpMock, answer: Any = None, **reply: Any) -> None:
    """Answer the lookup, then the history request, by default with the committed answer."""
    answer_lookup(http)
    if not reply:
        reply = {"json": history() if answer is None else answer}
    http.get(HISTORY_URL, **reply)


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


def queries(http: HttpMock) -> list[list[tuple[str, str]]]:
    """Each request's query as its ordered list of pairs, a repeated key kept."""
    return [list(call.request.url.params.multi_items()) for call in http.calls]


def urls(http: HttpMock) -> list[str]:
    """Each request's URL without its query."""
    return [str(call.request.url.copy_with(query=None)) for call in http.calls]
