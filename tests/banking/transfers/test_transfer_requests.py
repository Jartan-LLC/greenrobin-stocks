"""Deposits and withdrawals send 3.4.16's request, naming the default, and return a transfer.

A valid transfer without ``account_number`` reads the account listing, then sends one
form-encoded POST to ``ach/transfers/`` holding the four fields 3.4.16 sent and the default
account's number as ``account_id``, the amount as the numeric-input rule's plain string, and
returns the record Robinhood sends back as a ``BankTransfer``, or ``None`` when it sends none.
Every request is answered by the suite mock, which fails any unmocked one.
"""

import decimal
from decimal import Decimal

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.listing import INDIVIDUAL_NUMBER, register_listing, the_post
from tests.banking.transfers.support import (
    ACCEPTED,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS,
    TRANSFERS_URL,
    form,
    transfer,
    transfer_reply,
)
from tests.conftest import UUID, HttpMock

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def listing(http: HttpMock) -> None:
    """Every transfer here names the default account, which the listing gives."""
    register_listing(http)


@pytest.mark.parametrize(("name", "direction"), TRANSFERS)
def test_a_transfer_sends_one_form_post_with_the_four_fields_and_the_default_account(
    client: Client, http: HttpMock, name: str, direction: str
):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")

    call = the_post(http)
    assert call.request.url.query == b""
    assert call.request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    body = form(call)
    assert sorted(body) == ["account_id", "ach_relationship", "amount", "direction", "ref_id"]
    assert body["account_id"] == INDIVIDUAL_NUMBER
    assert body["amount"] == "100"
    assert body["direction"] == direction
    assert body["ach_relationship"] == RELATIONSHIP_URL
    assert UUID.match(body["ref_id"])


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_two_transfers_send_different_ref_ids(client: Client, http: HttpMock, name: str):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")
    transfer(client, name, RELATIONSHIP_URL, "100")

    first, second = (form(call)["ref_id"] for call in http.calls if call.request.method == "POST")
    assert first != second


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_returns_the_reply_as_a_bank_transfer(client: Client, http: HttpMock, name: str):
    reply = transfer_reply()
    http.post(TRANSFERS_URL, json=reply)

    result = transfer(client, name, RELATIONSHIP_URL, "100")

    assert isinstance(result, BankTransfer)
    assert result.amount == Decimal("100.00")
    assert isinstance(result.amount, Decimal)
    assert (
        result.id,
        result.state,
        result.direction,
        result.ach_relationship,
        result.ref_id,
    ) == (
        reply["id"],
        reply["state"],
        reply["direction"],
        reply["ach_relationship"],
        reply["ref_id"],
    )
    assert result.raw["extra"] == "synthetic"
    assert result.raw == transfer_reply()


# 3.4.16's reply


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_with_only_id_and_state_leaves_the_rest_absent(
    client: Client, http: HttpMock, name: str
):
    http.post(TRANSFERS_URL, json={"id": "TRANSFER1", "state": "pending"})

    result = transfer(client, name, RELATIONSHIP_URL, "100")

    assert isinstance(result, BankTransfer)
    assert (result.id, result.state) == ("TRANSFER1", "pending")
    assert (result.amount, result.direction, result.ach_relationship, result.ref_id) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "reply",
    [{"status": 204}, {"status": 200, "body": b""}, {"status": 200, "json": None}],
    ids=["204", "empty-200", "json-null"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_answered_with_no_record_returns_none(
    client: Client, http: HttpMock, name: str, reply: dict[str, object]
):
    http.post(TRANSFERS_URL, **reply)

    assert transfer(client, name, RELATIONSHIP_URL, "100") is None

    the_post(http)


@pytest.mark.parametrize(("amount", "expected"), ACCEPTED, ids=[e for _, e in ACCEPTED])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_accepted_amount_is_sent_as_its_plain_string(
    client: Client, http: HttpMock, name: str, amount: object, expected: str
):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, amount)

    assert form(the_post(http))["amount"] == expected


@pytest.mark.parametrize(("amount", "expected"), ACCEPTED, ids=[e for _, e in ACCEPTED])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_accepted_amount_is_sent_the_same_under_a_small_caller_context(
    client: Client, http: HttpMock, name: str, amount: object, expected: str
):
    http.post(TRANSFERS_URL, json=transfer_reply())
    caller = decimal.Context(prec=3, rounding=decimal.ROUND_FLOOR)

    with decimal.localcontext(caller) as context:
        transfer(client, name, RELATIONSHIP_URL, amount)
        assert (context.prec, context.rounding) == (3, decimal.ROUND_FLOOR)
        assert not any(context.flags.values())

    assert form(the_post(http))["amount"] == expected


# No upper bound


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_large_amount_is_sent_unchanged(client: Client, http: HttpMock, name: str):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "1000000000.00")

    assert form(the_post(http))["amount"] == "1000000000.00"
