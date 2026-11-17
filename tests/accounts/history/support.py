"""The portfolio-history tests' fixture, synthetic payloads and request helpers.

``fixtures/accounts.json`` is the committed ``load_account_profile`` listing with each
account's scrubbed number replaced, in every string it appears in, by a distinct synthetic
number, and its entries reordered so the marked default is listed last. The history
payloads are synthetic, in the shape the story assumes (ASM-000-1). Each helper builds a
fresh copy, so a case that edits its copy never changes another case's.
"""

import json
from pathlib import Path
from typing import Any

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

# The listed accounts' numbers: the marked default (listed last), then the other two.
DEFAULT, OTHER, THIRD = NUMBERS = ("910000001", "910000002", "910000003")
LISTING_URL = "https://api.robinhood.com/accounts/"
# Written here rather than imported, so the listing request is checked against the text
# the selection's architecture fixes; a listing without both parameters matches no reply.
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
DEFAULT_QUERY = {"interval": "hour", "span": "week", "bounds": "regular"}
ACCOUNT_URLS = tuple(f"{LISTING_URL}{number}/" for number in NUMBERS)

SERIES_TEXT_FIELDS = ("interval", "span", "bounds")
SERIES_NUMBER_FIELDS = (
    "open_equity",
    "adjusted_open_equity",
    "previous_close_equity",
    "adjusted_previous_close_equity",
    "total_return",
)
BAR_NUMBER_FIELDS = (
    "open_equity",
    "close_equity",
    "adjusted_open_equity",
    "adjusted_close_equity",
    "open_market_value",
    "close_market_value",
    "net_return",
)
SERIES_FIELDS = (*SERIES_TEXT_FIELDS, "open_time", *SERIES_NUMBER_FIELDS, "equity_historicals")
BAR_FIELDS = ("begins_at", *BAR_NUMBER_FIELDS, "session")


def history_url(number: str) -> str:
    """The URL of the history of the account ``number``."""
    return f"https://api.robinhood.com/portfolios/historicals/{number}/"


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


def history_payload() -> dict[str, Any]:
    """A synthetic history: every top-level field, and two bars with every bar field."""
    return {
        "interval": "hour",
        "span": "week",
        "bounds": "regular",
        "open_time": "2026-11-09T14:30:00Z",
        "open_equity": "12345.6700",
        "adjusted_open_equity": "12345.6700",
        "previous_close_equity": "12300.1200",
        "adjusted_previous_close_equity": "12300.1250",
        "total_return": "-0.38",
        "equity_historicals": [
            {
                "begins_at": "2026-11-09T14:30:00Z",
                "open_equity": "12345.6700",
                "close_equity": "12350.0100",
                "adjusted_open_equity": "12345.6700",
                "adjusted_close_equity": "12350.0100",
                "open_market_value": "10000.0000",
                "close_market_value": "10004.3400",
                "net_return": "4.3400",
                "session": "reg",
            },
            {
                "begins_at": "2026-11-09T15:30:00Z",
                "open_equity": "12350.0100",
                "close_equity": "12344.0000",
                "adjusted_open_equity": "12350.0100",
                "adjusted_close_equity": "12344.0000",
                "open_market_value": "10004.3400",
                "close_market_value": "9998.3300",
                "net_return": "-6.0100",
                "session": "reg",
            },
        ],
    }


def register_listing(http: HttpMock, payload: dict[str, Any]) -> None:
    """Answer one GET of the listing, carrying exactly the listing query, with ``payload``."""
    http.get(LISTING_URL, query=LISTING_QUERY, json=payload)


def register_history(http: HttpMock, number: str, **reply: Any) -> None:
    """Answer one GET of ``number``'s history with ``reply``.

    The request must carry the default query unless ``reply`` holds another ``query``;
    with no reply given, it answers ``history_payload()``.
    """
    reply.setdefault("query", DEFAULT_QUERY)
    if not {"json", "body"} & set(reply):
        reply["json"] = history_payload()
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
    """The history request of ``number``, with the default query unless ``query`` is given."""
    return ("GET", history_url(number), DEFAULT_QUERY if query is None else query)
