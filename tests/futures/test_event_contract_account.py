"""The event-contract account and every branch of its resolution, on both clients.

Payloads keep Robinhood's accounts answer shape
(``tests/futures/fixtures/event_contract_payloads.py``): the Ceres accounts list the futures
read uses, ``SWAP`` marking the event-contract account. A futures account isn't one: no
known source shows event contracts trading from it. With no ``SWAP`` entry, the
account-scoped reads answer ``[]`` from the accounts read alone.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, EventContractAccount, UnexpectedResponseError
from greenrobin_stocks._futures._reads.event_contract_routines import (
    resolve_event_contract_account,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.event_contract_payloads import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    BROKERAGE_NUMBER,
    FUTURES_ACCOUNT_ID,
    account,
    page,
)
from tests.futures.support import FAILURES, Failure, on_client, sent_header, sent_requests

pytestmark = pytest.mark.unit

FUTURES_ENTRY = account("FUTURES", id=FUTURES_ACCOUNT_ID)


def resolve(client: Client, account_number: Any = None) -> EventContractAccount | None:
    return client._run(resolve_event_contract_account(client._state, account_number))


# The account reads as a model


def test_the_event_contract_account_reads_as_a_model(client: Client, http: HttpMock):
    sent = account()
    http.get(ACCOUNTS_URL, json=page(FUTURES_ENTRY, sent))

    found = client.load_event_contract_profile()

    assert isinstance(found, EventContractAccount)
    assert found.raw == sent
    assert (found.id, found.accountType, found.rhsAccountNumber) == (
        ACCOUNT_ID,
        "SWAP",
        BROKERAGE_NUMBER,
    )
    assert found.rhfAccountNumber is None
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


# A given account number


def test_a_given_number_resolves_to_the_account_it_ties_to(client: Client, http: HttpMock):
    http.get(
        ACCOUNTS_URL,
        json=page(account(id=FUTURES_ACCOUNT_ID, rhsAccountNumber="5SYN09"), account()),
    )

    found = resolve(client, BROKERAGE_NUMBER)

    assert found is not None
    assert found.id == ACCOUNT_ID


def test_a_given_number_tied_only_to_a_futures_account_resolves_to_none(
    client: Client, http: HttpMock
):
    http.get(ACCOUNTS_URL, json=page(account("FUTURES", rhsAccountNumber="5SYN09")))

    assert resolve(client, "5SYN09") is None


def test_a_bad_number_is_refused_before_anything_is_sent(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="account_number"):
        resolve(client, "5SYN 1")

    assert http.calls == []


# With no event-contract account, no request names an account id

ACCOUNT_SCOPED: list[Any] = [
    pytest.param(on_client(lambda c: c.get_open_event_contract_positions()), id="positions"),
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
def test_an_event_contract_account_without_an_id_raises_naming_the_field(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(ACCOUNTS_URL, json=page(account(id=None)))

    with pytest.raises(UnexpectedResponseError, match="no id"):
        call(client)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# A failure raises, never None


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_accounts_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(ACCOUNTS_URL, **reply)

    with pytest.raises(raised):
        client.load_event_contract_profile()
