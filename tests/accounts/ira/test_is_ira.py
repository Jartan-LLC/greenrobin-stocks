"""ST-001: every ``Account`` says whether it is an IRA, from its ``brokerage_account_type``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent.
"""

import pytest

from greenrobin_stocks import Account, Client
from greenrobin_stocks._models.base import declared_fields
from tests.accounts.ira.support import (
    ABSENT,
    LISTING_REQUEST,
    NUMBERS,
    TRADITIONAL,
    account_request,
    answer_account,
    answer_listing,
    edited,
    entries,
    marked,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

TYPES = ("individual", "ira_roth", "ira_traditional")


# AC-001-1: the typed listing


def test_the_individual_account_is_no_ira_and_both_iras_are(client: Client, http: HttpMock):
    answer_listing(http, entries())

    accounts = client.get_all_accounts()

    assert [account.account_number for account in accounts] == list(NUMBERS)
    assert [account.is_ira for account in accounts] == [False, True, True]
    assert [account.brokerage_account_type for account in accounts] == list(TYPES)
    assert sent(http) == [LISTING_REQUEST]


# AC-001-1b: no type


@pytest.mark.parametrize("value", [ABSENT, None, ""], ids=["absent", "null", "empty"])
def test_an_account_with_no_type_reads_none(client: Client, http: HttpMock, value: object):
    individual, roth, traditional = entries()
    answer_listing(http, [individual, edited(roth, brokerage_account_type=value), traditional])

    first, second, third = client.get_all_accounts()

    assert second.is_ira is None
    assert second.brokerage_account_type is None
    assert (first.is_ira, third.is_ira) == (False, True)
    assert (first.brokerage_account_type, third.brokerage_account_type) == (
        "individual",
        "ira_traditional",
    )
    assert sent(http) == [LISTING_REQUEST]


# AC-001-1c and ASM-001-1: only the two known values, matched exactly


@pytest.mark.parametrize(
    "value",
    [
        "individual",
        "joint",
        "custodial",
        "IRA_ROTH",
        "Ira_Traditional",
        " ira_roth",
        "ira_roth ",
    ],
)
def test_any_other_type_reads_false_with_its_text_kept(client: Client, http: HttpMock, value: str):
    individual, roth, traditional = entries()
    answer_listing(http, [individual, edited(roth, brokerage_account_type=value), traditional])

    _, second, _ = client.get_all_accounts()

    assert second.is_ira is False
    assert second.brokerage_account_type == value
    assert sent(http) == [LISTING_REQUEST]


# AC-001-1d: the same attribute however the account was obtained


def test_an_ira_read_by_its_number_is_an_ira(client: Client, http: HttpMock):
    answer_account(http, TRADITIONAL, entries()[2])

    account = client.load_account_profile(account_number=TRADITIONAL)

    assert account.account_number == TRADITIONAL
    assert account.is_ira is True
    assert sent(http) == [account_request(TRADITIONAL)]


def test_an_ira_marked_as_the_default_is_an_ira(client: Client, http: HttpMock):
    answer_listing(http, marked(False, False, True))

    account = client.load_account_profile()

    assert account.account_number == TRADITIONAL
    assert account.is_ira is True
    assert sent(http) == [LISTING_REQUEST]


# AC-001-1e: is_ira is neither in .raw nor a declared field


def test_raw_is_each_entry_as_received_without_is_ira(client: Client, http: HttpMock):
    answer_listing(http, entries())

    accounts = client.get_all_accounts()

    for account, entry in zip(accounts, entries(), strict=True):
        assert account.raw == entry
        assert "is_ira" not in account.raw


def test_is_ira_is_not_a_declared_field():
    fields = declared_fields(Account)

    assert "brokerage_account_type" in fields
    assert "is_ira" not in fields
