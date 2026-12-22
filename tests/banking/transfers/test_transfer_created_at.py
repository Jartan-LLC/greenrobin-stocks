"""``BankTransfer.created_at`` reads when the transfer was created (#243).

Robinhood sends ``created_at`` on every bank transfer record, as a timestamp string. A transfer's
reply and a ``get_bank_transfers`` record read it as an aware ``datetime``, and a null or absent
one as ``None``, on both clients.
"""

from datetime import UTC, datetime
from typing import Any

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.bank_reads.support import BANK_TRANSFERS, page, transfer_record
from tests.banking.transfers.listing import register_listing
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    transfer,
    transfer_reply,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

# A synthetic creation time in the format Robinhood sends, with microseconds and a UTC offset;
# ``CREATED`` is the same instant in UTC.
CREATED_AT = "2026-12-18T10:40:00.123456-05:00"
CREATED = datetime(2026, 12, 18, 15, 40, 0, 123456, tzinfo=UTC)


def without_created_at(record: dict[str, Any]) -> dict[str, Any]:
    """``record`` with no ``created_at`` key."""
    return {k: v for k, v in record.items() if k != "created_at"}


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_reply_reads_created_at_as_an_aware_datetime(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, status=201, json=transfer_reply(created_at=CREATED_AT))

    result = transfer(client, name, RELATIONSHIP_URL, "100")

    assert isinstance(result, BankTransfer)
    assert result.created_at == CREATED
    assert result.created_at is not None
    assert result.created_at.utcoffset() is not None


@pytest.mark.parametrize(
    "reply",
    [transfer_reply(created_at=None), without_created_at(transfer_reply())],
    ids=["null", "absent"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_reply_with_no_created_at_reads_none(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any]
):
    register_listing(http)
    http.post(TRANSFERS_URL, status=201, json=reply)

    result = transfer(client, name, RELATIONSHIP_URL, "100")

    assert isinstance(result, BankTransfer)
    assert result.created_at is None


def test_a_bank_transfer_record_reads_created_at_as_an_aware_datetime(
    client: Client, http: HttpMock
):
    http.get(BANK_TRANSFERS, json=page(transfer_record(created_at=CREATED_AT)))

    [record] = client.get_bank_transfers()

    assert record.created_at == CREATED
    assert record.created_at is not None
    assert record.created_at.utcoffset() is not None


@pytest.mark.parametrize(
    "record",
    [transfer_record(created_at=None), without_created_at(transfer_record())],
    ids=["null", "absent"],
)
def test_a_bank_transfer_record_with_no_created_at_reads_none(
    client: Client, http: HttpMock, record: dict[str, Any]
):
    http.get(BANK_TRANSFERS, json=page(record))

    [read] = client.get_bank_transfers()

    assert read.created_at is None
