"""Shared values for the account-choice cases (ST-005): the listing copy and its variants.

The listing is the committed IRA listing's copy (synthetic values): one individual account,
one Roth IRA and one traditional IRA. Variants are built from a fresh copy. The listing's
URL and query are written out apart from the library's own, so a test pins the request a
transfer with ``account_number`` reads first, and the messages are copied as literals, so a
test pins their text.
"""

import json
from typing import Any

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.support import FIXTURES
from tests.conftest import API, HttpMock

LISTING_URL = f"{API}/accounts/"
LISTING_QUERY = "default_to_all_accounts=true&include_multiple_individual=true"
LISTING_PAGE_2 = f"{LISTING_URL}?cursor=page2"


def listing_page() -> dict[str, Any]:
    """A fresh copy of the listing's one page, so a test may change it."""
    return json.loads((FIXTURES / "get_all_accounts" / "001.json").read_text(encoding="utf-8"))


def entry_of(account_type: str) -> dict[str, Any]:
    """A fresh copy of the listed account whose ``brokerage_account_type`` is ``account_type``."""
    (entry,) = (e for e in listing_page()["results"] if e["brokerage_account_type"] == account_type)
    return entry


INDIVIDUAL_NUMBER: str = entry_of("individual")["account_number"]
ROTH_NUMBER: str = entry_of("ira_roth")["account_number"]
TRADITIONAL_NUMBER: str = entry_of("ira_traditional")["account_number"]
LISTED_NUMBERS = [INDIVIDUAL_NUMBER, ROTH_NUMBER, TRADITIONAL_NUMBER]

# Synthetic, of the listed numbers' form, and in no listed account.
UNLISTED_NUMBER = "920000009"

UNLISTED_MESSAGE = (
    "account_number isn't one of the accounts Robinhood lists for this login, "
    "so its type can't be read"
)
IRA_MESSAGE = (
    "account_number names an IRA: transfers into or out of an IRA aren't supported, since "
    "they need contribution or distribution fields the library doesn't send"
)
UNTYPED_MESSAGE = (
    "account_number names an account whose type Robinhood didn't send, "
    "so it can't be shown not to be an IRA"
)


def untyped_listing(how: str = "absent") -> dict[str, Any]:
    """The listing with the individual entry's type ``absent``, ``null`` or ``empty``."""
    listing = listing_page()
    (entry,) = (e for e in listing["results"] if e["account_number"] == INDIVIDUAL_NUMBER)
    if how == "absent":
        del entry["brokerage_account_type"]
    else:
        entry["brokerage_account_type"] = None if how == "null" else ""
    return listing


def page(*entries: dict[str, Any], next_url: str | None = None) -> dict[str, Any]:
    """A listing page holding ``entries``, linking to ``next_url``."""
    return {"next": next_url, "previous": None, "results": list(entries)}


def register_listing(http: HttpMock, listing: dict[str, Any] | None = None, **reply: Any) -> None:
    """Register the listing's first page: ``listing``, the fixture's page, or ``reply``."""
    if reply:
        http.get(f"{LISTING_URL}?{LISTING_QUERY}", **reply)
        return
    http.get(f"{LISTING_URL}?{LISTING_QUERY}", json=listing_page() if listing is None else listing)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    """Every request the mock received, as (method, URL with its query), in order."""
    return [(call.request.method, str(call.request.url)) for call in http.calls]


LISTING_GET = ("GET", f"{LISTING_URL}?{LISTING_QUERY}")
LISTING_PAGE_2_GET = ("GET", LISTING_PAGE_2)


def transfer_with_account(
    client: Client, name: str, ach_relationship: object, amount: object, account_number: object
) -> BankTransfer | None:
    """Call the transfer method ``name`` with ``account_number``, unchecked by the annotations."""
    method: Any = getattr(client, name)
    return method(ach_relationship, amount, account_number=account_number)
