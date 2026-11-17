"""Card transactions, stock loan, interest and margin-interest payments (CAP-003 ST-001).

Each read sends one GET with no query string and returns its models; the card read never
sends the stray ``type`` parameter (#18). Every case runs on both clients.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    CardTransaction,
    Client,
    InterestPayment,
    InterestPaymentAmount,
    MarginInterestCharge,
    StockLoanPayment,
    UnreadableFieldError,
)
from tests.banking.activity.support import (
    CARD_TRANSACTIONS_URL,
    INTEREST_PAYMENTS_URL,
    MARGIN_INTEREST_URL,
    STOCK_LOAN_PAYMENTS_URL,
    first_record,
    fixture,
    only_get,
    page,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

UTC = datetime.timedelta(0)


def card_record(**overrides: Any) -> dict[str, Any]:
    """A synthetic card transaction in the reported shape, with one extra field."""
    record: dict[str, Any] = {
        "id": "CARD1",
        "description": "Synthetic merchant purchase",
        "amount": "42.80",
        "category": "synthetic_category",
        "direction": "debit",
        "state": "completed",
        "initiated_at": "2026-01-02T03:04:05Z",
        "completed_at": "2026-01-03T04:05:06Z",
        "merchant": {"name": "Synthetic Merchant"},
        "extra": "synthetic",
    }
    record.update(overrides)
    return record


def assert_unreadable(error: UnreadableFieldError, path: str, value: str) -> None:
    """The conversion error names the model and field path, and never holds the value."""
    assert str(error).startswith(f"{path}: ")
    assert value not in str(error)
    assert value not in error.args[0]


# AC-001-1: one card record, read as a model


def test_a_card_record_is_read_as_a_card_transaction(client: Client, http: HttpMock):
    record = card_record()
    http.get(CARD_TRANSACTIONS_URL, json=page([record]))

    transactions = client.get_card_transactions()

    only_get(http, CARD_TRANSACTIONS_URL)
    assert len(transactions) == 1
    transaction = transactions[0]
    assert type(transaction) is CardTransaction
    assert transaction.id == "CARD1"
    assert transaction.description == "Synthetic merchant purchase"
    assert transaction.category == "synthetic_category"
    assert transaction.direction == "debit"
    assert transaction.state == "completed"
    assert transaction.amount == Decimal("42.80")
    assert str(transaction.amount) == "42.80"
    assert transaction.initiated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    assert transaction.completed_at == datetime.datetime(2026, 1, 3, 4, 5, 6, tzinfo=datetime.UTC)
    for stamp in (transaction.initiated_at, transaction.completed_at):
        assert stamp is not None
        assert stamp.utcoffset() == UTC
    assert transaction.raw["merchant"] == {"name": "Synthetic Merchant"}
    assert transaction.raw["extra"] == "synthetic"
    with pytest.raises(AttributeError):
        getattr(transaction, "merchant")  # noqa: B009 -- the lookup is the case


# AC-001-1b: #18, the committed card page sends no type parameter


def test_the_card_read_sends_no_type_parameter_and_reads_the_committed_page_empty(
    client: Client, http: HttpMock
):
    http.get(CARD_TRANSACTIONS_URL, json=fixture("get_card_transactions"))

    transactions = client.get_card_transactions()

    assert transactions == []
    sent = only_get(http, CARD_TRANSACTIONS_URL)
    assert "type" not in sent.request.url.params
    assert b"type" not in sent.request.url.query


# AC-001-2: stock loan payments, every field in raw


def test_a_stock_loan_record_is_kept_whole_in_raw(client: Client, http: HttpMock):
    record = {"s": "x", "n": 1, "o": {"k": "v"}}
    http.get(STOCK_LOAN_PAYMENTS_URL, json=page([record]))

    payments = client.get_stock_loan_payments()

    only_get(http, STOCK_LOAN_PAYMENTS_URL)
    assert len(payments) == 1
    assert type(payments[0]) is StockLoanPayment
    assert payments[0].raw == record


def test_the_committed_stock_loan_page_reads_empty(client: Client, http: HttpMock):
    http.get(STOCK_LOAN_PAYMENTS_URL, json=fixture("get_stock_loan_payments"))

    assert client.get_stock_loan_payments() == []
    only_get(http, STOCK_LOAN_PAYMENTS_URL)


# AC-001-3: interest payments from the committed page


def test_the_committed_interest_page_reads_as_one_interest_payment(client: Client, http: HttpMock):
    record = first_record("get_interest_payments")
    http.get(INTEREST_PAYMENTS_URL, json=fixture("get_interest_payments"))

    payments = client.get_interest_payments()

    only_get(http, INTEREST_PAYMENTS_URL)
    assert len(payments) == 1
    payment = payments[0]
    assert type(payment) is InterestPayment
    assert payment.id == record["id"]
    assert payment.account_number == record["account_number"]
    assert payment.direction == "credit"
    assert payment.payout_type == record["payout_type"]
    assert payment.reason == record["reason"]
    expected_stamp = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    for stamp in (payment.pay_date, payment.pay_period_start, payment.pay_period_end):
        assert stamp == expected_stamp
        assert stamp is not None
        assert stamp.utcoffset() == UTC
    amount = payment.amount
    assert type(amount) is InterestPaymentAmount
    assert amount.amount == Decimal("0.55")
    assert amount.currency_code == record["amount"]["currency_code"]
    assert amount.currency_id == record["amount"]["currency_id"]
    assert payment.raw == record


# AC-001-3b: an interest amount that can't be read


def test_an_interest_amount_that_is_not_an_object_raises_naming_the_field(
    client: Client, http: HttpMock
):
    record = first_record("get_interest_payments")
    record["amount"] = "0.55"
    http.get(INTEREST_PAYMENTS_URL, json=page([record]))

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_interest_payments()

    assert_unreadable(caught.value, "InterestPayment.amount", "0.55")


def test_an_unreadable_nested_interest_amount_raises_naming_its_path(
    client: Client, http: HttpMock
):
    record = first_record("get_interest_payments")
    record["amount"]["amount"] = "abc"
    http.get(INTEREST_PAYMENTS_URL, json=page([record]))

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_interest_payments()

    assert_unreadable(caught.value, "InterestPayment.amount.amount", "abc")


# AC-001-4: margin interest charges, every field in raw


def test_a_margin_interest_record_is_kept_whole_in_raw(client: Client, http: HttpMock):
    record = {"charge": "synthetic", "count": 2, "nested": {"key": None}}
    http.get(MARGIN_INTEREST_URL, json=page([record]))

    charges = client.get_margin_interest()

    only_get(http, MARGIN_INTEREST_URL)
    assert len(charges) == 1
    assert type(charges[0]) is MarginInterestCharge
    assert charges[0].raw == record


def test_the_committed_margin_interest_page_reads_empty(client: Client, http: HttpMock):
    http.get(MARGIN_INTEREST_URL, json=fixture("get_margin_interest"))

    assert client.get_margin_interest() == []
    only_get(http, MARGIN_INTEREST_URL)


# AC-001-6: card fields that can't be read


@pytest.mark.parametrize(
    ("field", "value"),
    [("amount", "abc"), ("initiated_at", "not a time")],
)
def test_an_unreadable_card_field_raises_naming_the_model_and_field(
    client: Client, http: HttpMock, field: str, value: str
):
    http.get(CARD_TRANSACTIONS_URL, json=page([card_record(**{field: value})]))

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_card_transactions()

    assert_unreadable(caught.value, f"CardTransaction.{field}", value)


# AC-001-6b: absent fields and values never seen


def test_a_card_record_holding_only_an_id_reads_every_other_field_absent(
    client: Client, http: HttpMock
):
    http.get(CARD_TRANSACTIONS_URL, json=page([{"id": "CARD1"}]))

    [transaction] = client.get_card_transactions()

    assert transaction.id == "CARD1"
    assert transaction.description is None
    assert transaction.amount is None
    assert transaction.category is None
    assert transaction.direction is None
    assert transaction.state is None
    assert transaction.initiated_at is None
    assert transaction.completed_at is None


def test_an_interest_direction_never_seen_reads_as_sent(client: Client, http: HttpMock):
    record = first_record("get_interest_payments")
    record["direction"] = "debit"
    http.get(INTEREST_PAYMENTS_URL, json=page([record]))

    [payment] = client.get_interest_payments()

    assert payment.direction == "debit"
