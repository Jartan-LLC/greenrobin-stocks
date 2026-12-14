"""The selection tests' fixtures, synthetic variants and request helpers.

``fixtures/accounts.json`` is the captured ``load_account_profile`` listing and
``fixtures/portfolio.json`` the one record of the captured ``load_portfolio_profile``
listing, with the scrubbed account number replaced by a distinct synthetic number per
account, in every string it appears in. Each loader parses the file afresh, so a case that
edits its copy into a variant never changes another case's.

A fixture ``tests/shared_fixtures.py``'s ``SHARED`` lists is read from its one copy in
``tests/fixtures/``, since other packages answer with the same payload.
"""

import json
from pathlib import Path
from typing import Any

from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture
from tests.support import edited

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
ACCOUNTS = f"{API}/accounts/"
PORTFOLIOS = f"{API}/portfolios/"
# The query every listing request must carry; a request without it matches no reply.
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
PAGE_2 = f"{ACCOUNTS}?cursor=page2"

# The listed accounts' numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
# A fourth account, for the mixed listing.
FOURTH = "900000004"
URLS = tuple(f"{ACCOUNTS}{number}/" for number in NUMBERS)


def listing() -> dict[str, Any]:
    """The copied listing: three accounts, the first marked as the default."""
    return read_fixture(FIXTURES / "accounts.json")


def entries() -> list[dict[str, Any]]:
    """The copied listing's three entries."""
    return listing()["results"]


def portfolio() -> dict[str, Any]:
    """The copied portfolio record of the default account."""
    return json.loads((FIXTURES / "portfolio.json").read_text(encoding="utf-8"))


def page(*items: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``items`` in the captured listing's shape."""
    return {"next": link, "previous": None, "results": list(items)}


def marked(*markers: object) -> list[dict[str, Any]]:
    """The three entries with ``is_default`` set to ``markers``, in listed order."""
    return [
        edited(entry, is_default=marker) for entry, marker in zip(entries(), markers, strict=True)
    ]


def default_last() -> list[dict[str, Any]]:
    """The three entries reordered so the marked default is listed last."""
    first, *rest = entries()
    return [*rest, first]


def renumbered(entry: dict[str, Any], number: str) -> dict[str, Any]:
    """``entry`` with its synthetic number replaced by ``number`` in every field holding it."""
    old = entry["account_number"]
    return {
        key: value.replace(old, number) if isinstance(value, str) else value
        for key, value in entry.items()
    }


def mixed() -> list[dict[str, Any]]:
    """A mixed listing: two individual accounts, a deactivated IRA and a Roth IRA."""
    first, second, third = entries()
    return [
        edited(first, brokerage_account_type="individual"),
        edited(second, brokerage_account_type="individual"),
        edited(
            third, brokerage_account_type="ira_traditional", deactivated=True, state="deactivated"
        ),
        edited(renumbered(entries()[2], FOURTH), brokerage_account_type="ira_roth"),
    ]


def answer_listing(http: HttpMock, *pages: list[dict[str, Any]], **reply: Any) -> None:
    """Register the listing's pages: the first with the listing query, the second at ``PAGE_2``.

    With ``reply`` instead of pages, register that reply for the first page.
    """
    if reply:
        http.get(ACCOUNTS, query=LISTING_QUERY, **reply)
        return
    first, *rest = pages
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(*first, link=PAGE_2 if rest else None))
    for later in rest:
        http.get(PAGE_2, json=page(*later))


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


LISTING_REQUEST = ("GET", ACCOUNTS, LISTING_QUERY)
PAGE_2_REQUEST = ("GET", ACCOUNTS, {"cursor": "page2"})


def portfolio_request(number: str) -> tuple[str, str, dict[str, str]]:
    return ("GET", f"{PORTFOLIOS}{number}/", {})


# The margin record's other keys, in .raw: those set on its one record, which no model in
# the module declares with the same name and kind, and those only ever null.
MARGIN_RAW_ONLY: dict[str, object] = {
    "day_trade_buying_power": "0.00",
    "day_trade_buying_power_held_for_orders": "0.00",
    "day_trade_ratio": "0.25",
    "day_trades_protection": True,
    "gold_equity_requirement": "0.00",
    "intraday_leverage_enabled": False,
    "leverage_enabled": True,
    "margin_limit": "0.00",
    "overnight_buying_power": "10.00",
    "overnight_buying_power_held_for_orders": "0.00",
    "overnight_ratio": "0.50",
    "pending_debit_card_debits": "0.00",
    "short_cash": "0.00",
    "short_cash_held": "0.00",
    "short_unsettled_credit": "0.00",
    "short_unsettled_debit": "0.00",
    "start_of_day_dtbp": "0.00",
    "start_of_day_overnight_buying_power": "10.00",
    "unallocated_margin_cash": "0.00",
    "margin_withdrawal_limit": None,
    "marked_pattern_day_trader_date": None,
    "pattern_day_trader_expiry_date": None,
}


MARGIN_NULL_ONLY = (
    "margin_withdrawal_limit",
    "marked_pattern_day_trader_date",
    "pattern_day_trader_expiry_date",
)
