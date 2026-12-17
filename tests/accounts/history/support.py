"""The portfolio-history tests' fixtures, synthetic answers and request helpers.

``fixtures/accounts.json`` is the captured ``load_account_profile`` listing with each
account's scrubbed number replaced, in every string it appears in, by a distinct synthetic
number, and its entries reordered so the marked default is listed last.
``fixtures/performance_week.json`` is a synthetic answer of Robinhood's portfolio
performance chart, in the shape the live reads showed (key names and JSON types only): one
``returns`` line of more than one segment. Its values are invented. Each helper
builds a fresh copy, so a case that edits its copy never changes another case's.
"""

import json
from pathlib import Path
from typing import Any

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

# The listed accounts' numbers: the marked default (listed last), then the other two.
DEFAULT, OTHER, THIRD = NUMBERS = ("910000001", "910000002", "910000003")
LISTING_URL = "https://api.robinhood.com/accounts/"
# The query every listing request must carry; a request without it matches no reply.
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
PERFORMANCE_URL = "https://bonfire.robinhood.com/portfolio/performance/"
# The query of the default span; a chart request without it matches no reply.
DEFAULT_QUERY = {
    "display_span": "week",
    "chart_type": "historical_portfolio",
    "include_all_hours": "true",
    "chart_style": "PERFORMANCE",
    "display_currency": "USD",
}
ACCOUNT_URLS = tuple(f"{LISTING_URL}{number}/" for number in NUMBERS)

SPANS = ("day", "week", "month", "3month", "ytd", "year", "all")
SERIES_FIELDS = (
    "id",
    "account_number",
    "display_span",
    "chart_type",
    "chart_style",
    "display_currency",
    "include_all_hours",
    "is_for_widget",
    "is_privacy_enabled",
    "page_direction",
    "spans",
    "points",
)
AMOUNTS = ("dollar_value", "dollar_value_for_return", "dollar_value_for_rate_of_return")
POINT_FIELDS = ("timestamp", "x", "y", *AMOUNTS)


def history_url(number: str) -> str:
    """The URL of the portfolio performance chart of the account ``number``."""
    return f"{PERFORMANCE_URL}{number}/"


def query_for(span: str) -> dict[str, str]:
    """The chart query for ``span``."""
    return {**DEFAULT_QUERY, "display_span": span}


def listing() -> dict[str, Any]:
    """The copied listing: three accounts, the marked default listed last."""
    return json.loads((FIXTURES / "accounts.json").read_text(encoding="utf-8"))


def listing_marking(*numbers: str) -> dict[str, Any]:
    """The listing with only the accounts ``numbers`` marked as the default; ``()`` marks none."""
    payload = listing()
    for entry in payload["results"]:
        entry["is_default"] = entry["account_number"] in numbers
    return payload


def listing_with_null_default_number() -> dict[str, Any]:
    """The listing whose marked default has a null ``account_number``."""
    payload = listing()
    for entry in payload["results"]:
        if entry["is_default"]:
            entry["account_number"] = None
    return payload


def listing_renumbering(old: str, new: str) -> dict[str, Any]:
    """The listing with the number ``old`` replaced by ``new`` in every string of its entry."""
    payload = listing()
    payload["results"] = [
        {
            key: value.replace(old, new) if isinstance(value, str) else value
            for key, value in entry.items()
        }
        for entry in payload["results"]
    ]
    return payload


def chart(number: str = DEFAULT) -> dict[str, Any]:
    """The synthetic chart answer, echoing the account ``number`` as the answer of its read."""
    answer = json.loads((FIXTURES / "performance_week.json").read_text(encoding="utf-8"))
    return {**answer, "account_number": number}


def received_points(answer: dict[str, Any]) -> list[Any]:
    """The points of ``answer``'s ``returns`` line, across its segments, in order."""
    (line,) = (line for line in answer["lines"] if line["identifier"] == "returns")
    return [point for segment in line["segments"] for point in segment["points"]]


def register_listing(http: HttpMock, payload: dict[str, Any]) -> None:
    """Answer one GET of the listing, carrying exactly the listing query, with ``payload``."""
    http.get(LISTING_URL, query=LISTING_QUERY, json=payload)


def register_history(http: HttpMock, number: str, **reply: Any) -> None:
    """Answer one GET of ``number``'s chart with ``reply``.

    The request must carry the default query unless ``reply`` holds another ``query``;
    with no reply given, it answers ``chart(number)``.
    """
    reply.setdefault("query", DEFAULT_QUERY)
    if not {"json", "body"} & set(reply):
        reply["json"] = chart(number)
    http.get(history_url(number), **reply)


def sent(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Each request as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


LISTING_REQUEST = ("GET", LISTING_URL, LISTING_QUERY)


def history_request(
    number: str, query: dict[str, str] | None = None
) -> tuple[str, str, dict[str, str]]:
    """The chart request of ``number``, with the default query unless ``query`` is given."""
    return ("GET", history_url(number), DEFAULT_QUERY if query is None else query)
