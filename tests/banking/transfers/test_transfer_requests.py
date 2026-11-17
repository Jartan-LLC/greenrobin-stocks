"""Deposits and withdrawals send 3.4.16's request and return a transfer (ST-001, ST-002).

A valid transfer sends one form-encoded POST to ``ach/transfers/`` holding exactly the
four fields 3.4.16 sent, the amount as the numeric-input rule's plain string, and returns
the record Robinhood sends back as a ``BankTransfer``, or ``None`` when it sends none.
Every request is answered by the suite mock, which fails any unmocked one.
"""

import decimal
from decimal import Decimal

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS,
    TRANSFERS_URL,
    form,
    only_call,
    transfer,
    transfer_reply,
)
from tests.conftest import UUID, HttpMock

pytestmark = pytest.mark.unit


# AC-001-1, AC-001-1b: one POST, form-encoded, exactly the four fields


@pytest.mark.parametrize(("name", "direction"), TRANSFERS)
def test_a_transfer_sends_one_form_post_with_exactly_the_four_fields(
    client: Client, http: HttpMock, name: str, direction: str
):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")

    call = only_call(http)
    assert call.request.method == "POST"
    assert str(call.request.url) == TRANSFERS_URL
    assert call.request.url.query == b""
    assert call.request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    body = form(call)
    assert sorted(body) == ["ach_relationship", "amount", "direction", "ref_id"]
    assert body["amount"] == "100"
    assert body["direction"] == direction
    assert body["ach_relationship"] == RELATIONSHIP_URL
    assert UUID.match(body["ref_id"])


# AC-001-1c: a fresh ref_id per call


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_two_transfers_send_different_ref_ids(client: Client, http: HttpMock, name: str):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")
    transfer(client, name, RELATIONSHIP_URL, "100")

    first, second = (form(call)["ref_id"] for call in http.calls)
    assert first != second


# AC-001-2: the reply as a BankTransfer, extras in .raw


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


# AC-001-2b: 3.4.16's reply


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


# AC-001-2c: no record sent back gives None, after the one POST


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

    only_call(http)


# AC-002-1: accepted amounts, sent as the rule's plain string, in any decimal context

ACCEPTED = [
    (Decimal("100.50"), "100.50"),
    ("100.50", "100.50"),
    ("0.01", "0.01"),
    (5, "5"),
    ("1e3", "1000"),
    (Decimal("1E+2"), "100"),
]


@pytest.mark.parametrize(("amount", "expected"), ACCEPTED, ids=[e for _, e in ACCEPTED])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_accepted_amount_is_sent_as_its_plain_string(
    client: Client, http: HttpMock, name: str, amount: object, expected: str
):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, amount)

    assert form(only_call(http))["amount"] == expected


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

    assert form(only_call(http))["amount"] == expected


# AC-002-6: no upper bound


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_large_amount_is_sent_unchanged(client: Client, http: HttpMock, name: str):
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "1000000000.00")

    assert form(only_call(http))["amount"] == "1000000000.00"
