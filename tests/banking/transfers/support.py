"""Shared values for the transfer and unlink cases: the fixture copy and synthetic replies.

The one linked relationship is read from the bank reads' copy of the captured fixture
(synthetic values), stored there only; every transfer and unlink reply is built here. The
URLs are written out apart from the library's own, so a test pins the URL a call sends to,
and the messages are copied as literals, so a test pins their text.
"""

import json
import logging
from pathlib import Path
from typing import Any, cast

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.bank_reads.support import FIXTURES as BANK_READS_FIXTURES
from tests.conftest import API, Call, HttpMock, sent

FIXTURES = Path(__file__).parent / "fixtures"

TRANSFERS_URL = f"{API}/ach/transfers/"

# A synthetic ref_id for transfer replies.
REPLY_REF_ID = "77777777-7777-4777-8777-777777777777"

RELATIONSHIP_MESSAGE = (
    "ach_relationship must be the url of a linked bank account (BankAccount.url): "
    "https://api.robinhood.com/ach/relationships/ then the account's id, then a slash"
)
BANK_ID_MESSAGE = "bank_id must be a linked bank account's id: ASCII letters, digits and hyphens"
ZERO_MESSAGE = "amount must be greater than zero"
PLACES_MESSAGE = "amount takes at most two decimal places as written; the library doesn't round it"

# Each transfer method, with the direction it sends.
TRANSFERS = [
    ("deposit_funds_to_robinhood_account", "deposit"),
    ("withdraw_funds_to_bank_account", "withdraw"),
]
TRANSFER_NAMES = [name for name, _ in TRANSFERS]


def relationship() -> dict[str, Any]:
    """A fresh copy of the fixture's one linked relationship, so a test may change it."""
    page = json.loads((BANK_READS_FIXTURES / "get_linked_bank_accounts" / "001.json").read_text())
    return page["results"][0]


RELATIONSHIP_ID: str = relationship()["id"]
RELATIONSHIP_URL: str = relationship()["url"]


def unlink_url(bank_id: str) -> str:
    """The unlink URL of one relationship."""
    return f"{API}/ach/relationships/{bank_id}/unlink/"


def transfer_reply(**overrides: Any) -> dict[str, Any]:
    """A synthetic transfer record holding the four fields sent, and one extra field."""
    reply: dict[str, Any] = {
        "id": "TRANSFER1",
        "state": "pending",
        "amount": "100.00",
        "direction": "deposit",
        "ach_relationship": RELATIONSHIP_URL,
        "ref_id": REPLY_REF_ID,
        "extra": "synthetic",
    }
    reply.update(overrides)
    return reply


def transfer(
    client: Client, name: str, ach_relationship: object, amount: object
) -> BankTransfer | None:
    """Call the transfer method ``name`` with the two arguments, unchecked by the annotations."""
    method: Any = getattr(client, name)
    return method(ach_relationship, amount)


def form(call: Call) -> dict[str, str]:
    """The decoded form body a recorded call sent."""
    body = sent(call)[2]
    assert isinstance(body, dict)
    return cast("dict[str, str]", body)


def only_call(http: HttpMock) -> Call:
    """The one request the mock received."""
    assert len(http.calls) == 1
    return http.calls[0]


def watch_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every record of the package, from DEBUG up."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


def package_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """The captured records of any ``greenrobin_stocks`` logger."""
    return [r for r in caplog.records if r.name.startswith("greenrobin_stocks")]


def assert_no_banking_record(caplog: pytest.LogCaptureFixture) -> None:
    """No record from the banking slot, and none at WARNING or above from the package."""
    records = package_records(caplog)
    assert [r for r in records if r.name.startswith("greenrobin_stocks._banking")] == []
    assert [r for r in records if r.levelno >= logging.WARNING] == []


def assert_refused_quietly(
    error: BaseException, http: HttpMock, caplog: pytest.LogCaptureFixture, *, own: bool = True
) -> None:
    """A refusal sent nothing and logged nothing; one of the area's own chains nothing.

    The numeric-input rule's errors (``own=False``) come from ``_models.numeric_input``,
    which keeps the decimal module's signal as context and suppresses it from the traceback.
    """
    assert http.calls == []
    assert package_records(caplog) == []
    assert error.__cause__ is None
    if own:
        assert error.__context__ is None
