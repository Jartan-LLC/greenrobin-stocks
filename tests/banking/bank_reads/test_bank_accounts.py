"""Linked bank accounts and one bank account's details as ``BankAccount`` models.

One GET with no query, every declared field read as the captured copy holds it, every page,
unlinked relationships listed, the brokerage account matched to the account listing, and
nothing remembered between calls. Values are compared by key and never printed.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import BankAccount, Client
from greenrobin_stocks._models.base import build, declared_fields
from tests.banking.bank_reads.support import (
    ACCOUNTS,
    LISTING_QUERY,
    RELATIONSHIP_ID,
    RELATIONSHIPS,
    assert_first_get,
    fixture,
    info_url,
    only_get,
    page,
    relationship,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

# The fields read as the record holds them: text and true-or-false values.
AS_SENT = [
    "id",
    "url",
    "account",
    "unlink",
    "state",
    "verified",
    "bank_account_nickname",
    "bank_account_number",
    "bank_account_type",
    "bank_account_holder_name",
    "bank_routing_number",
    "verification_method",
    "source_type",
    "has_outgoing_wire_details",
]
# The captured copy's timestamps are written with this offset.
FIXTURE_OFFSET = timedelta(hours=-4)


def assert_reads_the_captured_record(account: BankAccount, record: dict[str, Any]) -> None:
    """Every declared field of ``account`` reads as the captured ``record`` holds it."""
    for key in AS_SENT:
        assert getattr(account, key) == record[key], key
    assert isinstance(account.initial_deposit, Decimal)
    assert account.initial_deposit == Decimal("0.00")
    for key in ("created_at", "first_created_at"):
        value = getattr(account, key)
        assert isinstance(value, datetime), key
        assert value.utcoffset() == FIXTURE_OFFSET, key
        assert value == datetime.fromisoformat(record[key]), key
    assert account.unlinked_at is None
    assert account.raw == record


def test_the_captured_listing_reads_as_one_bank_account(client: Client, http: HttpMock):
    http.get(RELATIONSHIPS, json=fixture("get_linked_bank_accounts"))

    accounts = client.get_linked_bank_accounts()

    only_get(http, RELATIONSHIPS)
    assert [type(account) for account in accounts] == [BankAccount]
    assert_reads_the_captured_record(accounts[0], relationship())


def test_the_null_and_nested_fields_are_reachable_through_raw_only(client: Client, http: HttpMock):
    http.get(RELATIONSHIPS, json=fixture("get_linked_bank_accounts"))

    [account] = client.get_linked_bank_accounts()

    assert isinstance(account.raw["available_payment_rails"], dict)
    for key in ("withdrawal_limit", "wire_routing_number", "available_payment_rails"):
        assert key in account.raw
        with pytest.raises(AttributeError):
            getattr(account, key)


# The keys the live reads saw only null, named in the class docstring.
NULL_ONLY = (
    "document_request",
    "verification_workflow_id",
    "verify_micro_deposits",
    "wire_routing_number",
    "withdrawal_limit",
)


def test_the_null_only_keys_stay_in_raw_named_in_the_docstring():
    account = build(BankAccount, relationship() | dict.fromkeys(NULL_ONLY))

    for name in NULL_ONLY:
        assert name not in declared_fields(BankAccount), name
        assert not hasattr(account, name), name
        assert account.raw[name] is None, name
        assert f"``{name}``" in (BankAccount.__doc__ or ""), name


def test_account_and_routing_numbers_keep_their_leading_zeros(client: Client, http: HttpMock):
    record = relationship() | {"bank_routing_number": "021000021", "bank_account_number": "0042"}
    http.get(RELATIONSHIPS, json=page(record))

    [account] = client.get_linked_bank_accounts()

    assert account.bank_routing_number == "021000021"
    assert account.bank_account_number == "0042"


def test_two_pages_are_returned_in_page_order_after_two_gets(client: Client, http: HttpMock):
    link = f"{RELATIONSHIPS}?cursor=page2"
    first = relationship() | {"id": "11111111-1111-4111-8111-111111111111"}
    second = relationship() | {"id": "22222222-2222-4222-8222-222222222222"}
    http.get(RELATIONSHIPS, json=page(first, link=link))
    http.get(link, json=page(second))

    accounts = client.get_linked_bank_accounts()

    assert [account.id for account in accounts] == [first["id"], second["id"]]
    assert len(http.calls) == 2
    assert_first_get(http.calls[0], RELATIONSHIPS)
    assert http.calls[1].request.method == "GET"
    assert str(http.calls[1].request.url) == link


def test_an_empty_listing_reads_as_an_empty_list(client: Client, http: HttpMock):
    http.get(RELATIONSHIPS, json=page())

    assert client.get_linked_bank_accounts() == []
    only_get(http, RELATIONSHIPS)


def test_an_unlinked_relationship_is_listed_beside_a_linked_one(client: Client, http: HttpMock):
    unlinked = relationship() | {
        "id": "33333333-3333-4333-8333-333333333333",
        "state": "unlinked",
        "unlinked_at": "2026-11-17T00:00:00.000000Z",
    }
    http.get(RELATIONSHIPS, json=page(relationship(), unlinked))

    accounts = client.get_linked_bank_accounts()

    assert [account.state for account in accounts] == [relationship()["state"], "unlinked"]
    assert accounts[0].unlinked_at is None
    unlinked_at = accounts[1].unlinked_at
    assert unlinked_at is not None
    assert unlinked_at == datetime(2026, 11, 17, tzinfo=UTC)
    assert unlinked_at.utcoffset() == timedelta(0)


def test_a_bank_accounts_account_is_a_listed_brokerage_accounts_url(client: Client, http: HttpMock):
    entries = [
        {"account_number": "900000001", "url": f"{ACCOUNTS}900000001/"},
        {"account_number": "900000002", "url": relationship()["account"]},
    ]
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(*entries))
    http.get(RELATIONSHIPS, json=fixture("get_linked_bank_accounts"))

    listed = client.get_all_accounts()
    [account] = client.get_linked_bank_accounts()

    assert account.account is not None
    assert listed[1].url == account.account
    assert listed[0].url != account.account


def test_one_bank_accounts_details_read_as_the_captured_record(client: Client, http: HttpMock):
    http.get(info_url(RELATIONSHIP_ID), json=fixture("get_bank_account_info"))

    account = client.get_bank_account_info(RELATIONSHIP_ID)

    only_get(http, info_url(RELATIONSHIP_ID))
    assert isinstance(account, BankAccount)
    assert_reads_the_captured_record(account, fixture("get_bank_account_info"))


def test_nothing_is_remembered_between_two_calls(client: Client, http: HttpMock):
    second = relationship() | {"id": "44444444-4444-4444-8444-444444444444"}
    http.get(RELATIONSHIPS, json=page(relationship()))
    http.get(RELATIONSHIPS, json=page(second))

    first_ids = [account.id for account in client.get_linked_bank_accounts()]
    second_ids = [account.id for account in client.get_linked_bank_accounts()]

    assert first_ids == [RELATIONSHIP_ID]
    assert second_ids == [second["id"]]
    assert len(http.calls) == 2
