"""Shared values for the account-choice cases: the listing copy and its variants.

The listing is the captured IRA listing's copy (synthetic values): one individual account,
one Roth IRA and one traditional IRA. Variants are built from a fresh copy. The listing's
URL and query are written out apart from the library's own, so a test pins the request a
transfer reads first, and the messages are copied as literals, so a test pins their text.
"""

from typing import Any

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.support import FIXTURES, TRANSFERS_URL
from tests.conftest import API, Call, HttpMock
from tests.shared_fixtures import read_fixture

LISTING_URL = f"{API}/accounts/"
LISTING_QUERY = "default_to_all_accounts=true&include_multiple_individual=true"
LISTING_PAGE_2 = f"{LISTING_URL}?cursor=page2"


def listing_page() -> dict[str, Any]:
    """A fresh copy of the listing's one page, so a test may change it."""
    return read_fixture(FIXTURES / "get_all_accounts" / "001.json")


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
# Synthetic: one of the listed numbers' form, in no captured account, and one holding letters.
OTHER_INDIVIDUAL_NUMBER = "920000004"
MIXED_NUMBER = "5RX00001"

UNLISTED_MESSAGE = "account_number isn't one of the accounts Robinhood lists for this login"
CASE_MESSAGE = "account_number matches more than one listed account when letter case is ignored"
IRA_MESSAGE = (
    "account_number names a retirement account (IRA): transfers into or out of an IRA "
    "aren't supported"
)
UNTYPED_MESSAGE = (
    "account_number names an account whose type Robinhood didn't send, "
    "so it can't be shown not to be an IRA"
)
DEFAULT_IRA_MESSAGE = (
    "the default account is an IRA: transfers into or out of an IRA aren't supported, and a "
    "bank deposit or withdrawal can only use the default account"
)
DEFAULT_UNTYPED_MESSAGE = (
    "Robinhood didn't send the default account's type, so it can't be shown not to be an "
    "IRA; a bank deposit or withdrawal can only use the default account"
)
NOT_DEFAULT_MESSAGE = (
    "account_number names an account other than the default, the only one a bank deposit or "
    "withdrawal can use; move cash between your accounts with transfer_funds_between_accounts"
)
DEFAULT_NOTE = (
    "A bank deposit or withdrawal can only use the default account, so none can be made "
    "until the listing has a single default account, whatever account_number is passed."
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


def default_listing(account_type: str | None, how: str = "null") -> dict[str, Any]:
    """The listing with the default, the individual entry, typed ``account_type``.

    ``None`` leaves it untyped, ``how`` as ``untyped_listing`` takes it.
    """
    if account_type is None:
        return untyped_listing(how)
    listing = listing_page()
    (entry,) = (e for e in listing["results"] if e["is_default"] is True)
    entry["brokerage_account_type"] = account_type
    return listing


def marking(*marks: bool) -> dict[str, Any]:
    """The listing's three accounts, the first ``len(marks)`` marked as given, the rest not."""
    listing = listing_page()
    for entry, mark in zip(listing["results"], [*marks, False, False, False], strict=False):
        entry["is_default"] = mark
    return listing


def with_other_individual(listing: dict[str, Any]) -> dict[str, Any]:
    """``listing`` with an individual account ``OTHER_INDIVIDUAL_NUMBER`` appended, unmarked."""
    listing["results"].append(
        {**entry_of("individual"), "account_number": OTHER_INDIVIDUAL_NUMBER, "is_default": False}
    )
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


def the_post(http: HttpMock) -> Call:
    """The transfer's POST, once the mock received only the listing's read, then it."""
    assert requests_sent(http) == [LISTING_GET, ("POST", TRANSFERS_URL)]
    return http.calls[1]


def transfer_with_account(
    client: Client, name: str, ach_relationship: object, amount: object, account_number: object
) -> BankTransfer | None:
    """Call the transfer method ``name`` with ``account_number``, unchecked by the annotations."""
    method: Any = getattr(client, name)
    return method(ach_relationship, amount, account_number=account_number)
