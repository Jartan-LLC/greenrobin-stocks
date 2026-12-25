"""Shared values for the bank-read cases: the URLs, fixture copies and synthetic records.

Every payload is a copy of a captured fixture (synthetic values) or a synthetic record
built here. The URLs are written out apart from the library's own, so a test pins the URL
each read sends to, and the messages are copied as literals, so a test pins their text.
"""

from pathlib import Path
from typing import Any

from greenrobin_stocks import BankAccount, BankTransfer, Client, UnifiedTransfer
from greenrobin_stocks._models.base import Model
from tests.conftest import API, Call, HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

RELATIONSHIPS = f"{API}/ach/relationships/"
BANK_TRANSFERS = f"{API}/ach/transfers/"
RECEIVED_TRANSFERS = f"{API}/ach/received/transfers/"
UNIFIED_TRANSFERS = "https://bonfire.robinhood.com/paymenthub/unified_transfers/"
ACCOUNTS = f"{API}/accounts/"
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}


def direction_message(direction: str) -> str:
    """The ``ValueError`` a refused ``direction`` raises, showing it."""
    return f"direction must be None or 'received', not {direction!r}"


def bank_id_message(bank_id: str) -> str:
    """The ``ValueError`` a refused ``bank_id`` raises, showing it."""
    return (
        "bank_id must be a linked bank account's id, one or more ASCII letters, digits or '-', "
        f"not {bank_id!r}"
    )


# A synthetic ref_id for transfer records.
REF_ID = "77777777-7777-4777-8777-777777777777"

# Each list read: its case id, method name, keyword arguments, URL and model.
LISTS: list[tuple[str, str, dict[str, Any], str, type[Model]]] = [
    ("linked", "get_linked_bank_accounts", {}, RELATIONSHIPS, BankAccount),
    ("transfers", "get_bank_transfers", {}, BANK_TRANSFERS, BankTransfer),
    ("received", "get_bank_transfers", {"direction": "received"}, RECEIVED_TRANSFERS, BankTransfer),
    ("unified", "get_unified_transfers", {}, UNIFIED_TRANSFERS, UnifiedTransfer),
]
LIST_IDS = [case for case, *_ in LISTS]

# The bank reads, each called with arguments a logged-in call would accept.
READS: list[tuple[str, dict[str, Any]]] = [
    ("get_linked_bank_accounts", {}),
    ("get_bank_account_info", {"bank_id": "synthetic-id"}),
    ("get_bank_transfers", {}),
    ("get_unified_transfers", {}),
]
READ_NAMES = [name for name, _ in READS]


def fixture(name: str) -> dict[str, Any]:
    """A fresh parse of the captured reply of the read ``name``, so a test may change it."""
    return read_fixture(FIXTURES / name / "001.json")


def relationship() -> dict[str, Any]:
    """A fresh copy of the listing copy's one linked relationship."""
    return fixture("get_linked_bank_accounts")["results"][0]


RELATIONSHIP_ID: str = relationship()["id"]
RELATIONSHIP_URL: str = relationship()["url"]


def info_url(bank_id: str) -> str:
    """The URL of one relationship's details."""
    return f"{RELATIONSHIPS}{bank_id}/"


def page(*results: Any, link: str | None = None) -> dict[str, Any]:
    """A synthetic page holding ``results``, linking to ``link``."""
    return {"next": link, "previous": None, "results": list(results)}


def transfer_record(**overrides: Any) -> dict[str, Any]:
    """A synthetic bank-transfer record holding ``BankTransfer``'s fields and one extra."""
    record: dict[str, Any] = {
        "id": "TRANSFER1",
        "state": "completed",
        "amount": "25.10",
        "direction": "deposit",
        "ach_relationship": RELATIONSHIP_URL,
        "ref_id": REF_ID,
        "extra": "synthetic",
    }
    record.update(overrides)
    return record


def unified_record(**overrides: Any) -> dict[str, Any]:
    """A synthetic unified-transfer record in the reported shape, and one extra field."""
    record: dict[str, Any] = {
        "id": "UNIFIED1",
        "originating_account_id": "SYNTHETIC1",
        "originating_account_type": "rhs_account",
        "receiving_account_id": "SYNTHETIC2",
        "receiving_account_type": "rhs_roth_ira",
        "transfer_type": "internal",
        "amount": "7000.00",
        "currency": "usd",
        "direction": "push",
        "state": "completed",
        "extra": "synthetic",
    }
    record.update(overrides)
    return record


def call(client: Client, name: str, **kwargs: Any) -> Any:
    """Call the read ``name`` on ``client`` with ``kwargs``, unchecked by the annotations."""
    method: Any = getattr(client, name)
    return method(**kwargs)


def assert_first_get(sent: Call, url: str) -> Call:
    """A recorded call is a GET to ``url`` with no query string at all."""
    assert sent.request.method == "GET"
    assert str(sent.request.url) == url
    assert sent.request.url.query == b""
    return sent


def only_get(http: HttpMock, url: str) -> Call:
    """The one request the mock received: a GET to ``url`` with no query string."""
    assert len(http.calls) == 1
    return assert_first_get(http.calls[0], url)
