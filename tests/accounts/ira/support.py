"""The IRA tests' fixture, its variants and request helpers.

``fixtures/accounts.json`` is the captured ``load_account_profile`` listing with the
scrubbed account number replaced by a distinct synthetic number per account, in every string
holding it, and the scrubbed ``brokerage_account_type`` values replaced by ``individual``,
``ira_roth`` and ``ira_traditional`` in listed order.

The per-IRA read fixtures are the Roth IRA's ``account``, ``portfolio``, ``positions``,
``open_positions`` and ``day_trades`` replies. Their keys, and each position's, are the
field names a read-only capture of both IRAs recorded; their values are synthetic, copied
from the listing's Roth entry and the records tests' fixtures, renumbered to ``ROTH``.
``ira_reply`` renumbers one to either IRA.

Each loader parses the file afresh, so a case that edits its copy never changes another case's.
"""

import json
from pathlib import Path
from typing import Any

from tests.conftest import HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
ACCOUNTS = f"{API}/accounts/"
PORTFOLIOS = f"{API}/portfolios/"
POSITIONS = f"{API}/positions/"
# The query every listing request must carry; a request without it matches no reply.
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}

# The listed accounts' numbers, in listed order; the individual account is the marked default.
INDIVIDUAL, ROTH, TRADITIONAL = NUMBERS = ("920000001", "920000002", "920000003")

# Each IRA's brokerage_account_type.
IRA_TYPES = {ROTH: "ira_roth", TRADITIONAL: "ira_traditional"}

# Marks a key to remove, for an absent field.
ABSENT = object()


def listing() -> dict[str, Any]:
    """The typed listing: an individual account marked as the default, then two IRAs."""
    return json.loads((FIXTURES / "accounts.json").read_text(encoding="utf-8"))


def ira_reply(name: str, number: str) -> Any:
    """``fixtures/<name>.json``, the Roth IRA's reply, as the reply for the IRA numbered ``number``.

    The number and the ``ira_roth`` type are replaced in the file's text, so every string
    holding them, the URLs included, names that IRA.
    """
    text = (FIXTURES / f"{name}.json").read_text(encoding="utf-8")
    return json.loads(text.replace(ROTH, number).replace('"ira_roth"', f'"{IRA_TYPES[number]}"'))


def entries() -> list[dict[str, Any]]:
    """The typed listing's three entries."""
    return listing()["results"]


def edited(entry: dict[str, Any], **fields: object) -> dict[str, Any]:
    """``entry`` with ``fields`` set, or removed where the value is ``ABSENT``."""
    for name, value in fields.items():
        if value is ABSENT:
            entry.pop(name, None)
        else:
            entry[name] = value
    return entry


def marked(*markers: object) -> list[dict[str, Any]]:
    """The three entries with ``is_default`` set to ``markers``, in listed order."""
    return [
        edited(entry, is_default=marker) for entry, marker in zip(entries(), markers, strict=True)
    ]


def iras_first() -> list[dict[str, Any]]:
    """The three entries reordered so both IRAs are listed before the individual account."""
    individual, roth, traditional = entries()
    return [roth, traditional, individual]


def individual_alone() -> list[dict[str, Any]]:
    """A listing of the individual account alone."""
    return entries()[:1]


def answer_listing(http: HttpMock, listed: list[dict[str, Any]]) -> None:
    """Register ``listed`` as the listing's one page, for the listing query only."""
    http.get(
        ACCOUNTS, query=LISTING_QUERY, json={"next": None, "previous": None, "results": listed}
    )


def answer_account(http: HttpMock, number: str, entry: dict[str, Any]) -> None:
    """Register ``entry`` as the record of the account numbered ``number``."""
    http.get(f"{ACCOUNTS}{number}/", json=entry)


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


def account_request(number: str) -> tuple[str, str, dict[str, str]]:
    return ("GET", f"{ACCOUNTS}{number}/", {})
