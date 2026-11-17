"""Bank and unified transfer history as models (ST-002 AC-002-1 to 1d, AC-002-3 to 3c).

Bank transfers in either direction read as ``BankTransfer``, unified transfers as
``UnifiedTransfer``; each read sends one GET with no query to its own URL, follows every
page, and reads an empty page as ``[]``.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import BankTransfer, Client, UnifiedTransfer
from tests.banking.bank_reads.support import (
    BANK_TRANSFERS,
    RECEIVED_TRANSFERS,
    RELATIONSHIP_URL,
    UNIFIED_TRANSFERS,
    assert_first_get,
    call,
    fixture,
    only_get,
    page,
    transfer_record,
    unified_record,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

UNIFIED_TEXT = [
    "id",
    "originating_account_id",
    "originating_account_type",
    "receiving_account_id",
    "receiving_account_type",
    "transfer_type",
    "currency",
    "direction",
    "state",
]
# Each direction: the keyword arguments and the URL it reads.
DIRECTIONS: list[tuple[dict[str, str], str]] = [
    ({}, BANK_TRANSFERS),
    ({"direction": "received"}, RECEIVED_TRANSFERS),
]
DIRECTION_IDS = ["made", "received"]


# AC-002-1


def test_a_bank_transfer_reads_as_a_bank_transfer(client: Client, http: HttpMock):
    http.get(BANK_TRANSFERS, json=page(transfer_record()))

    transfers = client.get_bank_transfers()

    only_get(http, BANK_TRANSFERS)
    assert [type(transfer) for transfer in transfers] == [BankTransfer]
    [transfer] = transfers
    assert isinstance(transfer.amount, Decimal)
    assert transfer.amount == Decimal("25.10")
    assert transfer.ach_relationship == RELATIONSHIP_URL
    assert transfer.raw["extra"] == "synthetic"
    assert transfer.raw == transfer_record()


# AC-002-1b


def test_received_transfers_are_read_from_the_received_list_only(client: Client, http: HttpMock):
    http.get(RECEIVED_TRANSFERS, json=page(transfer_record(id="RECEIVED1")))

    transfers = client.get_bank_transfers(direction="received")

    only_get(http, RECEIVED_TRANSFERS)
    assert [type(transfer) for transfer in transfers] == [BankTransfer]
    assert transfers[0].id == "RECEIVED1"
    assert transfers[0].amount == Decimal("25.10")


# AC-002-1c


def test_the_committed_bank_transfer_page_reads_empty(client: Client, http: HttpMock):
    http.get(BANK_TRANSFERS, json=fixture("get_bank_transfers"))

    assert client.get_bank_transfers() == []
    only_get(http, BANK_TRANSFERS)


# AC-002-1d


@pytest.mark.parametrize(("kwargs", "url"), DIRECTIONS, ids=DIRECTION_IDS)
def test_two_pages_in_either_direction_are_returned_after_two_gets(
    client: Client, http: HttpMock, kwargs: dict[str, str], url: str
):
    link = f"{url}?cursor=page2"
    http.get(url, json=page(transfer_record(id="T1"), transfer_record(id="T2"), link=link))
    http.get(link, json=page(transfer_record(id="T3")))

    transfers = call(client, "get_bank_transfers", **kwargs)

    assert [transfer.id for transfer in transfers] == ["T1", "T2", "T3"]
    assert len(http.calls) == 2
    assert_first_get(http.calls[0], url)
    assert str(http.calls[1].request.url) == link


# AC-002-3


def test_a_unified_transfer_reads_as_a_unified_transfer(client: Client, http: HttpMock):
    http.get(UNIFIED_TRANSFERS, json=page(unified_record()))

    transfers = client.get_unified_transfers()

    only_get(http, UNIFIED_TRANSFERS)
    assert [type(transfer) for transfer in transfers] == [UnifiedTransfer]
    [transfer] = transfers
    record = unified_record()
    for key in UNIFIED_TEXT:
        assert getattr(transfer, key) == record[key], key
    assert isinstance(transfer.amount, Decimal)
    assert transfer.amount == Decimal("7000.00")
    assert transfer.raw["extra"] == "synthetic"
    with pytest.raises(AttributeError):
        getattr(transfer, "extra")  # noqa: B009 -- the lookup is the case


# AC-002-3b


def test_two_bonfire_pages_are_returned_after_two_gets(client: Client, http: HttpMock):
    link = f"{UNIFIED_TRANSFERS}?cursor=page2"
    http.get(UNIFIED_TRANSFERS, json=page(unified_record(id="U1"), link=link))
    http.get(link, json=page(unified_record(id="U2")))

    transfers = client.get_unified_transfers()

    assert [transfer.id for transfer in transfers] == ["U1", "U2"]
    assert len(http.calls) == 2
    assert_first_get(http.calls[0], UNIFIED_TRANSFERS)
    assert str(http.calls[1].request.url) == link
    assert http.calls[1].request.url.host == "bonfire.robinhood.com"


# AC-002-3c


def test_a_unified_record_holding_only_an_id_reads_every_other_field_absent(
    client: Client, http: HttpMock
):
    http.get(UNIFIED_TRANSFERS, json=page({"id": "U1"}))

    [transfer] = client.get_unified_transfers()

    assert transfer.id == "U1"
    for key in [*UNIFIED_TEXT[1:], "amount"]:
        assert getattr(transfer, key) is None, key


def test_an_empty_unified_page_reads_as_an_empty_list(client: Client, http: HttpMock):
    http.get(UNIFIED_TRANSFERS, json=page())

    assert client.get_unified_transfers() == []
    only_get(http, UNIFIED_TRANSFERS)
