"""The event-contract account and every branch of its resolution, on both clients.

Payloads keep Robinhood's accounts answer shape
(``tests/futures/fixtures/event_contract_payloads.py``): the Ceres accounts list the futures
read uses, ``SWAP`` marking the event-contract account. A futures account isn't one: no
known source shows event contracts trading from it. With no ``SWAP`` entry, the
account-scoped reads answer ``[]`` from the accounts read alone.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    EventContractAccount,
    IncompleteResponseError,
    MultipleProductAccountsError,
    RequestFailedError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.event_contract_payloads import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    BROKERAGE_NUMBER,
    FUTURES_ACCOUNT_ID,
    account,
    orders_url,
    page,
    positions_url,
)
from tests.futures.support import FAILURES, Failure, on_client, sent_header, sent_requests
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

FUTURES_ENTRY = account("FUTURES", id=FUTURES_ACCOUNT_ID)
SECOND_ACCOUNT_ID = "e0e0e0e0-0000-4000-8000-0000000000c3"


# The account reads as a model


def test_the_event_contract_account_reads_as_a_model(client: Client, http: HttpMock):
    sent = account()
    http.get(ACCOUNTS_URL, json=page(FUTURES_ENTRY, sent))

    found = client.load_event_contract_profile()

    assert isinstance(found, EventContractAccount)
    assert found.raw == sent
    assert (found.id, found.account_type, found.rhs_account_number) == (
        ACCOUNT_ID,
        "SWAP",
        BROKERAGE_NUMBER,
    )
    assert found.rhf_account_number is None
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    # Only futures requests are known to carry the header.
    assert sent_header(http, "rh-contract-protected") == [None]


# No event-contract account reads None; a futures account isn't one


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(page(), id="empty-results"),
        pytest.param(page(FUTURES_ENTRY), id="futures-only"),
    ],
)
def test_no_event_contract_account_reads_none(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    http.get(ACCOUNTS_URL, json=answer)

    assert client.load_event_contract_profile() is None
    assert len(http.calls) == 1


# Several event-contract accounts raise, with nothing sent after the accounts read

ACCOUNT_READS: list[Any] = [
    pytest.param(on_client(lambda c: c.load_event_contract_profile()), id="profile"),
    pytest.param(on_client(lambda c: c.get_all_event_contract_positions()), id="positions"),
    pytest.param(on_client(lambda c: c.get_all_event_contract_orders()), id="orders"),
]


@pytest.mark.parametrize("call", ACCOUNT_READS)
def test_two_event_contract_accounts_raise_after_the_accounts_read_alone(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(ACCOUNTS_URL, json=page(account(), FUTURES_ENTRY, account(id=SECOND_ACCOUNT_ID)))
    # Answers for either account's id, so a read that took one would be seen.
    for account_id in (ACCOUNT_ID, SECOND_ACCOUNT_ID):
        for url in (positions_url(account_id), orders_url(account_id)):
            http.get(url, json=page())

    with pytest.raises(MultipleProductAccountsError) as raised:
        call(client)

    assert (raised.value.product, raised.value.listed) == ("event contracts", 2)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


def test_futures_accounts_dont_count_as_event_contract_accounts(client: Client, http: HttpMock):
    http.get(
        ACCOUNTS_URL,
        json=page(FUTURES_ENTRY, account(), account("FUTURES", id=SECOND_ACCOUNT_ID)),
    )

    found = client.load_event_contract_profile()

    assert found is not None
    assert found.id == ACCOUNT_ID


def test_an_entry_after_the_event_contract_account_that_isnt_an_object_raises(
    client: Client, http: HttpMock
):
    not_an_account: Any = "not an account"
    http.get(ACCOUNTS_URL, json=page(account(), not_an_account))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": an account isn't an object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.load_event_contract_profile()


# With no event-contract account, no request names an account id

ACCOUNT_SCOPED: list[Any] = [
    pytest.param(on_client(lambda c: c.get_all_event_contract_positions()), id="positions"),
    pytest.param(on_client(lambda c: c.get_all_event_contract_orders()), id="orders"),
]


@pytest.mark.parametrize("call", ACCOUNT_SCOPED)
def test_with_no_event_contract_account_an_account_scoped_read_sends_nothing_more(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(ACCOUNTS_URL, json=page(FUTURES_ENTRY))

    assert call(client) == []
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


@pytest.mark.parametrize("call", ACCOUNT_SCOPED)
def test_an_event_contract_account_without_an_id_raises_incomplete_response_error(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(ACCOUNTS_URL, json=page(account(id=None)))

    with pytest.raises(IncompleteResponseError) as raised:
        call(client)

    error = raised.value
    assert not isinstance(error, RequestFailedError)
    assert (error.field, error.subject) == ("id", "event-contract account")
    assert (
        str(error) == f"Robinhood's answer for 'event-contract account' has no id; {ANSWER_CLAUSE}"
    )
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# A failure raises, never None


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_accounts_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(ACCOUNTS_URL, **reply)

    with pytest.raises(raised):
        client.load_event_contract_profile()
