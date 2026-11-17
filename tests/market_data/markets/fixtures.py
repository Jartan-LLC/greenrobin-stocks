"""The markets' fixtures, copied from scrubbed captures of Robinhood's answers, and variants.

Seven files are byte copies. The three markets-list copies differ in one edit only: the
captured list writes every ``mic`` as ``xxxx`` and every link with the same ``xxxx`` path,
so each record gets a distinct synthetic MIC (``MICS``, in order) in ``mic`` and in place of
that path segment of ``url`` and ``todays_hours``, which makes a lookup and the link it
follows testable. Each ``load`` parses the file afresh, so a case that edits its copy into
a synthetic variant never changes another case's.
"""

import json
from pathlib import Path
from typing import Any

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
MARKETS = f"{API}/markets/"
MOVERS = f"{API}/midlands/movers/sp500/"
# The second page of a synthetic two-page answer.
CURSOR = {"cursor": "synthetic"}
MARKETS_PAGE_2 = f"{MARKETS}?cursor=synthetic"
MOVERS_PAGE_2 = f"{MOVERS}?cursor=synthetic&direction=up"

# One request as the mock saw it: (method, URL without its query, query parameters).
Request = tuple[str, str, dict[str, str]]

# The synthetic MICs of the copied markets list, in Robinhood's order.
MICS = ("XNYS", "XNAS", "XASE", "ARCX", "BATS", "IEXG", "XCBO", "OTCM")
# The committed date every hours link names.
DATE = "2026-01-02"


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return json.loads((FIXTURES / name / f"{n:03}.json").read_text(encoding="utf-8"))


def hours_url(market: str, date: str = DATE) -> str:
    """The hours link of ``market`` on ``date``, as Robinhood writes it."""
    return f"{MARKETS}{market}/hours/{date}/"


def markets_page() -> dict[str, Any]:
    """The copied markets list: one page of eight markets."""
    return load("get_markets")


def market(mic: str) -> dict[str, Any]:
    """The copied list's record of ``mic``."""
    [record] = [r for r in markets_page()["results"] if r["mic"] == mic]
    return record


def hours(*, next_open: str | None = None) -> dict[str, Any]:
    """The copied hours answer, its ``next_open_hours`` link set to ``next_open`` if given."""
    answer = load("get_market_hours")
    if next_open is not None:
        answer["next_open_hours"] = next_open
    return answer


def movers_page() -> dict[str, Any]:
    """The copied S&P 500 movers answer."""
    return load("get_top_movers_sp500")


def page(*records: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the committed page shape, linking to ``link``."""
    return {"next": link, "previous": None, "results": list(records)}


def sent(http: HttpMock) -> list[Request]:
    """Each request the mock received as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]
