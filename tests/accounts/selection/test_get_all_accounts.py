"""ST-001: every account Robinhood lists, on both clients, as models.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied listing
and synthetic variants of it, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Account,
    AccountCashBalance,
    Client,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.selection.support import (
    LISTING_REQUEST,
    NUMBERS,
    PAGE_2,
    PAGE_2_REQUEST,
    URLS,
    answer_listing,
    edited,
    entries,
    mixed,
    page,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

ACCOUNT_NUMBER_FIELDS = (
    "portfolio_cash",
    "buying_power",
    "onbp",
    "cash",
    "cash_available_for_withdrawal",
    "cash_available_for_withdrawal_without_margin",
    "cash_held_for_orders",
    "cash_held_for_options_collateral",
    "uncleared_deposits",
    "unsettled_funds",
    "unsettled_debit",
    "sma",
    "sma_held_for_orders",
    "crypto_buying_power",
    "max_ach_early_access_amount",
    "amount_eligible_for_deposit_cancellation",
)


def written(value: object) -> Decimal | None:
    """A number field's expected value: the written string as a ``Decimal``, or ``None``."""
    return None if value is None else Decimal(str(value))


# AC-001-1, AC-001-3: the copied listing, in order, with one request


def test_every_listed_account_is_returned_in_order_with_one_request(client: Client, http: HttpMock):
    listed = entries()
    answer_listing(http, entries())

    accounts = client.get_all_accounts()

    assert [type(account) for account in accounts] == [Account] * 3
    assert [account.account_number for account in accounts] == list(NUMBERS)
    assert [account.url for account in accounts] == list(URLS)
    assert [account.is_default for account in accounts] == [True, False, False]
    for account, entry in zip(accounts, listed, strict=True):
        assert account.type == entry["type"]
        assert account.brokerage_account_type == entry["brokerage_account_type"]
        assert account.raw == entry
    assert sent(http) == [LISTING_REQUEST]


# AC-001-2: nothing dropped for type, state, deactivation or the marker


def test_no_account_is_dropped_for_its_type_state_deactivation_or_marker(
    client: Client, http: HttpMock
):
    listed = mixed()
    answer_listing(http, mixed())

    accounts = client.get_all_accounts()

    assert [account.raw for account in accounts] == listed
    assert [account.brokerage_account_type for account in accounts] == [
        "individual",
        "individual",
        "ira_traditional",
        "ira_roth",
    ]
    assert [account.deactivated for account in accounts] == [False, False, True, False]


# AC-001-4, AC-001-4b, AC-001-4c: pages


def test_both_pages_are_read_in_order(client: Client, http: HttpMock):
    first, second, third = entries()
    answer_listing(http, [first, second], [third])

    accounts = client.get_all_accounts()

    assert [account.account_number for account in accounts] == list(NUMBERS)
    assert sent(http) == [LISTING_REQUEST, PAGE_2_REQUEST]
    assert str(http.calls[1].request.url) == PAGE_2


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param({"status": 500, "json": {"detail": "x"}}, RequestRefusedError, id="500"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_failing_second_page_raises_and_returns_no_partial_list(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    first, second, _ = entries()
    answer_listing(http, json=page(first, second, link=PAGE_2))
    http.get(PAGE_2, **reply)

    with pytest.raises(error):
        client.get_all_accounts()

    assert sent(http) == [LISTING_REQUEST, PAGE_2_REQUEST]


def test_an_empty_listing_gives_an_empty_list(client: Client, http: HttpMock):
    answer_listing(http, [])

    assert client.get_all_accounts() == []


# AC-001-5, AC-001-5b: the model's kinds


def test_the_first_account_reads_its_fields_with_their_kinds(client: Client, http: HttpMock):
    [entry, *_] = entries()
    answer_listing(http, entries())

    account = client.get_all_accounts()[0]

    for name in ACCOUNT_NUMBER_FIELDS:
        assert getattr(account, name) == written(entry[name]), name
    assert account.sma is None
    assert isinstance(account.cash, Decimal)
    assert (account.is_default, account.deactivated) == (True, False)
    assert account.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    assert account.updated_at is not None
    assert account.updated_at.tzinfo is not None
    balances = account.cash_balances
    assert isinstance(balances, AccountCashBalance)
    assert balances.raw == entry["cash_balances"]
    assert balances.cash == Decimal(entry["cash_balances"]["cash"])
    assert balances.backup_withholding_total == Decimal("0.0000")
    assert balances.is_primary_account is True
    assert account.margin_balances is None
    assert account.raw["nickname"] == ""
    assert account.raw["rhs_account_number"] == entry["rhs_account_number"]
    for undeclared in ("nickname", "rhs_account_number"):
        with pytest.raises(AttributeError):
            getattr(account, undeclared)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("is_default", "yes", "Account.is_default: expected true or false"),
        ("cash", "abc", "Account.cash: expected a decimal number"),
    ],
)
def test_an_unconvertible_value_raises_for_the_whole_call(
    client: Client, http: HttpMock, field: str, value: str, message: str
):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, **{field: value}), third])

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_accounts()

    assert str(raised.value) == message
    assert value not in str(raised.value)
