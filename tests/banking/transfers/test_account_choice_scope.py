"""What account choice leaves out: leaks, records of its own, public names (ST-005, D-5).

A transfer with ``account_number`` and each of its refusals leak no account number into a
log record or an exception; the slot logs nothing of its own; the new routine and messages
are package-private and none is a 3.4.16 name; both clients' docstrings say what the
parameter does and when it is refused.
"""

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, BankTransfer, Client
from greenrobin_stocks import _banking as banking_slot
from greenrobin_stocks._banking import _transfers
from greenrobin_stocks._banking._transfers import routines
from greenrobin_stocks._core import REMOVED_NAMES
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    LISTED_NUMBERS,
    ROTH_NUMBER,
    TRADITIONAL_NUMBER,
    UNLISTED_NUMBER,
    register_listing,
    transfer_with_account,
    untyped_listing,
)
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    package_records,
    transfer_reply,
    watch_logs,
)
from tests.banking.transfers.test_transfer_surface import flat_doc
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

PLANTED = [*LISTED_NUMBERS, UNLISTED_NUMBER]
NEW_NAMES = ["check_transfer_account", "UNLISTED_MESSAGE", "IRA_MESSAGE", "UNTYPED_MESSAGE"]

ACCOUNT_PHRASES = [
    "``account_number``",
    "the account the bank relationship is linked to",
    "reads the account listing first",
    "an IRA",
    "an account whose type Robinhood didn't send",
    "a number the listing doesn't hold",
    "before the transfer is sent",
    "before any money moves",
]


# The leak check: no planted number in a record or an exception


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_sent_transfer_with_an_account_leaks_no_account_number(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply(account_id=INDIVIDUAL_NUMBER))

    with leak_check(*PLANTED) as check:
        result = transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)
        check.inspect(result)

    assert isinstance(result, BankTransfer)
    assert len(check.records) >= 2


@pytest.mark.parametrize(
    ("number", "listing"),
    [
        (ROTH_NUMBER, None),
        (TRADITIONAL_NUMBER, None),
        (INDIVIDUAL_NUMBER, "untyped"),
        (UNLISTED_NUMBER, None),
    ],
    ids=["roth", "traditional", "untyped", "unlisted"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refusal_after_the_listing_leaks_no_account_number(
    client: Client, http: HttpMock, name: str, number: str, listing: str | None
):
    register_listing(http, untyped_listing() if listing else None)

    with leak_check(*PLANTED) as check:
        with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the leak is what is checked
            transfer_with_account(client, name, RELATIONSHIP_URL, "100", number)
        check.inspect(raised.value)


@pytest.mark.parametrize(
    ("value", "error"),
    [("A1-B2", ValueError), ("A1 B2", ValueError), (b"A1B2", TypeError)],
    ids=["hyphen", "space", "bytes"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_number_leaks_no_value(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    with leak_check("A1", "B2") as check:
        with pytest.raises(error) as raised:
            transfer_with_account(client, name, RELATIONSHIP_URL, "100", value)
        check.inspect(raised.value)

    assert http.calls == []


# No record of the slot's own


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_sent_transfer_with_an_account_logs_nothing_from_the_banking_slot(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    records = package_records(caplog)
    assert records != []
    assert [r for r in records if r.name.startswith("greenrobin_stocks._banking")] == []


# No public name, no 3.4.16 name


@pytest.mark.parametrize("new_name", NEW_NAMES)
def test_the_new_routine_and_messages_are_package_private(new_name: str):
    assert hasattr(routines, new_name)
    assert new_name not in greenrobin_stocks.__all__
    assert new_name not in banking_slot.__all__
    assert new_name not in _transfers.__all__
    assert not hasattr(greenrobin_stocks, new_name)


def test_no_module_level_name_of_the_routines_is_a_removed_name():
    names = {name for name in vars(routines) if not name.startswith("__")}

    assert set(NEW_NAMES) <= names
    assert names & REMOVED_NAMES == set()


# D-5: both clients' docstrings say what account_number does


@pytest.mark.parametrize("phrase", ACCOUNT_PHRASES)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda c: c.__name__)
def test_each_transfer_docstring_says_what_account_number_does(cls: type, name: str, phrase: str):
    assert phrase in flat_doc(getattr(cls, name))
