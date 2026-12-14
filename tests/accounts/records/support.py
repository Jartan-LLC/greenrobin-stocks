"""The records tests' fixtures, synthetic variants and request helpers.

The fixtures are the captured payloads, copied once: the profiles as captured, and
the positions, dividends, account listing and portfolio with the scrubbed account number
replaced by ``800000001`` in every string holding it (``800000002`` and ``800000003`` for the
listing's other two accounts). The positions and dividends name made-up instruments, and
their prices are scaled by a fixed factor per instrument. Each loader parses its file afresh,
so a case that edits its copy into a variant never changes another case's.
"""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture
from tests.support import LETTERED, edited

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
USER = f"{API}/user/"
BASIC_INFO = f"{API}/user/basic_info/"
INVESTMENT_PROFILE = f"{API}/user/investment_profile/"
ADDITIONAL_INFO = f"{API}/user/additional_info/"
POSITIONS = f"{API}/positions/"
DIVIDENDS = f"{API}/dividends/"
ACCOUNTS = f"{API}/accounts/"
PORTFOLIOS = f"{API}/portfolios/"
UNIFIED = "https://bonfire.robinhood.com/accounts/unified/"
# Spelled out, so a listing request without both parameters matches no reply.
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}

# The listed accounts' numbers, in listed order; the first is the marked default.
FIRST, SECOND, THIRD = NUMBERS = ("800000001", "800000002", "800000003")

Request = tuple[str, str, dict[str, str]]


def load(name: str) -> Any:
    """A fresh parse of ``fixtures/<name>.json``."""
    return read_fixture(FIXTURES / f"{name}.json")


def unified_items() -> list[dict[str, Any]]:
    """The unified fixture's two items: ``FIRST``'s, holding every path, then ``SECOND``'s."""
    return load("unified_accounts")["results"]


def account_url(number: str) -> str:
    return f"{ACCOUNTS}{number}/"


def page(*items: dict[str, Any], link: str | None = None) -> dict[str, Any]:
    """A page of ``items`` in the captured shape."""
    return {"next": link, "previous": None, "results": list(items)}


def page_link(url: str) -> str:
    """The second page's link of a read of ``url``: HTTPS, on Robinhood's API host."""
    return f"{url}?cursor=page2"


def positions() -> list[dict[str, Any]]:
    """The copied positions: three, the second the only non-zero one."""
    return load("positions")["results"]


def open_positions() -> list[dict[str, Any]]:
    """The copied open positions: one."""
    return load("open_positions")["results"]


def dividends() -> list[dict[str, Any]]:
    """The copied dividends: three, paid, of ``FIRST``; the second and third share a stock."""
    return load("dividends")["results"]


def two_account_dividends() -> list[dict[str, Any]]:
    """The copied dividends, the third moved to ``SECOND``: two of ``FIRST``, one of it."""
    first, second, third = dividends()
    return [first, second, edited(third, account=account_url(SECOND))]


def four_state_dividends() -> list[dict[str, Any]]:
    """Dividends paid ``0.10``, reinvested ``0.0333``, pending ``5.00`` and voided ``7.00``."""
    entry = dividends()[0]
    return [
        {**entry, "state": state, "amount": amount}
        for state, amount in (
            ("paid", "0.10"),
            ("reinvested", "0.0333"),
            ("pending", "5.00"),
            ("voided", "7.00"),
        )
    ]


def accounts() -> list[dict[str, Any]]:
    """The copied listing's three accounts, the first marked as the default."""
    return load("accounts")["results"]


def default_last() -> list[dict[str, Any]]:
    """The three accounts reordered so the marked default is listed last."""
    first, *rest = accounts()
    return [*rest, first]


def marked(*markers: object) -> list[dict[str, Any]]:
    """The three accounts with ``is_default`` set to ``markers``, in listed order."""
    return [
        edited(entry, is_default=marker) for entry, marker in zip(accounts(), markers, strict=True)
    ]


def lettered() -> list[dict[str, Any]]:
    """The three accounts, the second numbered ``LETTERED``."""
    first, second, third = accounts()
    return [first, edited(second, account_number=LETTERED), third]


def account(number: str) -> dict[str, Any]:
    """The listed account numbered ``number``."""
    [entry] = [entry for entry in accounts() if entry["account_number"] == number]
    return entry


def portfolio(number: str = FIRST) -> dict[str, Any]:
    """The copied portfolio record, renumbered to ``number``'s account."""
    record = load("portfolio")
    return {
        key: value.replace(FIRST, number) if isinstance(value, str) else value
        for key, value in record.items()
    }


def answer_pages(http: HttpMock, url: str, *pages: list[dict[str, Any]], **query: str) -> None:
    """Register ``url``'s pages: the first with ``query``, a second at its ``page_link``."""
    first, *rest = pages
    link = page_link(url) if rest else None
    http.get(url, query=query, json=page(*first, link=link))
    for later in rest:
        http.get(link or url, json=page(*later))


def answer_listing(http: HttpMock, entries: list[dict[str, Any]]) -> None:
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(*entries))


def sent(http: HttpMock) -> list[Request]:
    """Each request as (method, URL without its query, query parameters), in order."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def get(url: str, **query: str) -> Request:
    return ("GET", url, query)


def renumbered(entries: list[dict[str, Any]], number: str) -> list[dict[str, Any]]:
    """``entries``, each with ``account_number`` set to ``number``: positions or lots of it."""
    return [edited(entry, account_number=number) for entry in entries]


def dividends_request(number: str) -> Request:
    """The first page request of ``number``'s dividends, filtered to it."""
    return get(DIVIDENDS, account_numbers=number)


LISTING_REQUEST = get(ACCOUNTS, **LISTING_QUERY)
DIVIDENDS_PAGE_2 = get(DIVIDENDS, cursor="page2")


def in_order(names: list[str], wanted: list[str]) -> bool:
    """Whether every name of ``wanted`` is in ``names``, in ``wanted``'s order."""
    return [name for name in names if name in wanted] == wanted


# The texts every collection read shares, each on one line once the docstring's own line breaks
# are joined.
COLLECTION_TEXTS = (
    "account_number: The account or accounts to read (a ``str``, or a sequence of ``str``); "
    "``None`` reads the default account.",
    "TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a "
    "generator raises it too.",
    "ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence is "
    "empty, or a number isn't one the listing holds, or matches two listed numbers only when "
    "letter case is ignored; a sequence's entry is named ``account_number[i]``.",
    "DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists "
    "several and marks none or several as the default.",
    "a listed entry isn't a JSON object, or, without ``account_number``, has an ``is_default`` "
    'other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an '
    "``account_number`` that isn't a "
    "string; or, without ``account_number``, the default account has no number or one that "
    "isn't ASCII letters and digits",
    "UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts",
)


def joined(text: str) -> str:
    return " ".join(text.split())


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


# Set in the live read but declared by no other lot model, so left unnamed in ``.raw``.
CLOSED_LOT_UNNAMED = (
    "close_date",
    "close_fee",
    "close_lot_id",
    "close_order_uuid",
    "close_tran_type",
    "fees",
    "is_gk_sync",
    "open_fee",
    "realized_gain_loss",
    "tax_gain_loss",
)
