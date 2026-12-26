"""The futures account and every branch of its resolution, on both clients.

Payloads keep Robinhood's accounts answer shape (``tests/futures/fixtures/futures_payloads.py``):
one ``results`` list of every Ceres account, ``FUTURES`` marking the futures one, paged by a
``next`` link. With no futures account, every account-scoped read answers ``[]`` or ``None``
from the accounts read alone: no request names an account id.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    FuturesAccount,
    IncompleteResponseError,
    MultipleProductAccountsError,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    BROKERAGE_NUMBER,
    FUTURES_NUMBER,
    HEADER,
    SECOND_ACCOUNT_ID,
    SWAP_ACCOUNT_ID,
    account,
    orders_url,
    page,
    pnl_url,
    positions_url,
)
from tests.futures.support import (
    FAILURES,
    Failure,
    on_client,
    sent_header,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

NEXT_ACCOUNTS = f"{ACCOUNTS_URL}?cursor=synthetic-page-2"
THIRD_ACCOUNT_ID = "f0f0f0f0-0000-4000-8000-0000000000c4"


# The account reads as a model


def test_the_futures_account_reads_as_a_model(client: Client, http: HttpMock):
    sent = account()
    http.get(ACCOUNTS_URL, json=page(account("SWAP", id=SWAP_ACCOUNT_ID), sent))

    found = client.load_futures_profile()

    assert isinstance(found, FuturesAccount)
    assert found.raw == sent
    assert (found.id, found.account_type) == (ACCOUNT_ID, "FUTURES")
    assert (found.rhs_account_number, found.rhf_account_number) == (
        BROKERAGE_NUMBER,
        FUTURES_NUMBER,
    )
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


def test_the_accounts_list_is_read_from_every_page(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=page(account("SWAP"), next_value=NEXT_ACCOUNTS))
    http.get(NEXT_ACCOUNTS, json=page(account()))

    found = client.load_futures_profile()

    assert found is not None
    assert found.account_type == "FUTURES"
    assert [url for _, url in sent_requests(http)] == [ACCOUNTS_URL, ACCOUNTS_URL]
    assert sent_header(http, HEADER[0]) == [HEADER[1], HEADER[1]]


# Several futures accounts raise, with nothing sent after the accounts read

ACCOUNT_READS: list[Any] = [
    pytest.param(on_client(lambda c: c.load_futures_profile()), id="profile"),
    pytest.param(on_client(lambda c: c.get_all_futures_positions()), id="positions"),
    pytest.param(on_client(lambda c: c.get_all_futures_orders()), id="orders"),
    pytest.param(on_client(lambda c: c.get_futures_pnl()), id="pnl"),
]


@pytest.mark.parametrize("call", ACCOUNT_READS)
def test_two_futures_accounts_raise_after_the_accounts_read_alone(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(
        ACCOUNTS_URL,
        json=page(account(id=SECOND_ACCOUNT_ID), account("SWAP", id=SWAP_ACCOUNT_ID), account()),
    )
    # Answers for either futures account's id, so a read that took one would be seen.
    for account_id in (ACCOUNT_ID, SECOND_ACCOUNT_ID):
        for url in (positions_url(account_id), orders_url(account_id)):
            http.get(url, json=page())
        http.get(pnl_url(account_id), json={})

    with pytest.raises(MultipleProductAccountsError) as raised:
        call(client)

    assert (raised.value.product, raised.value.listed) == ("futures", 2)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


def test_futures_accounts_on_different_pages_are_counted_together(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=page(account(), next_value=NEXT_ACCOUNTS))
    http.get(NEXT_ACCOUNTS, json=page(account(id=SECOND_ACCOUNT_ID), account(id=THIRD_ACCOUNT_ID)))

    with pytest.raises(MultipleProductAccountsError) as raised:
        client.load_futures_profile()

    assert raised.value.listed == 3
    assert [url for _, url in sent_requests(http)] == [ACCOUNTS_URL, ACCOUNTS_URL]


def test_only_entries_typed_futures_exactly_are_counted(client: Client, http: HttpMock):
    http.get(
        ACCOUNTS_URL,
        json=page(
            account("SWAP", id=SWAP_ACCOUNT_ID),
            account("futures", id=SECOND_ACCOUNT_ID),
            account(accountType=REMOVED, id=THIRD_ACCOUNT_ID),
            account(),
        ),
    )

    found = client.load_futures_profile()

    assert found is not None
    assert found.id == ACCOUNT_ID


# No futures account reads None, and raises nothing


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(page(), id="empty-results"),
        pytest.param(page(account("SWAP"), account("SYNTHETIC")), id="no-futures-entry"),
        pytest.param(page(account(accountType=REMOVED)), id="no-type"),
        pytest.param(page(account("futures")), id="other-case"),
    ],
)
def test_no_futures_account_reads_none(client: Client, http: HttpMock, answer: dict[str, Any]):
    http.get(ACCOUNTS_URL, json=answer)

    assert client.load_futures_profile() is None
    assert len(http.calls) == 1


# With no futures account, no request names an account id

ACCOUNT_SCOPED: list[Any] = [
    pytest.param(on_client(lambda c: c.get_all_futures_positions()), [], id="positions"),
    pytest.param(on_client(lambda c: c.get_all_futures_orders()), [], id="orders"),
    pytest.param(on_client(lambda c: c.get_futures_pnl()), None, id="pnl"),
]


@pytest.mark.parametrize(("call", "expected"), ACCOUNT_SCOPED)
def test_with_no_futures_account_an_account_scoped_read_sends_nothing_more(
    client: Client, http: HttpMock, call: Callable[[Client], object], expected: object
):
    http.get(ACCOUNTS_URL, json=page(account("SWAP", id=SWAP_ACCOUNT_ID)))
    # Answers for the event-contract account's id, so a read that took it would be seen.
    for url in (positions_url(SWAP_ACCOUNT_ID), orders_url(SWAP_ACCOUNT_ID)):
        http.get(url, json=page())
    http.get(pnl_url(SWAP_ACCOUNT_ID), json={})

    assert call(client) == expected
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


@pytest.mark.parametrize(
    "call", [p.values[0] for p in ACCOUNT_SCOPED], ids=["positions", "orders", "pnl"]
)
@pytest.mark.parametrize("missing", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_futures_account_without_an_id_raises_incomplete_response_error(
    client: Client, http: HttpMock, call: Callable[[Client], object], missing: object
):
    http.get(ACCOUNTS_URL, json=page(account(id=missing)))

    with pytest.raises(IncompleteResponseError) as raised:
        call(client)

    error = raised.value
    assert not isinstance(error, RequestFailedError)
    assert (error.field, error.subject) == ("id", "futures account")
    assert str(error) == f"Robinhood's answer for 'futures account' has no id; {ANSWER_CLAUSE}"
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


@pytest.mark.parametrize(
    "call", [p.values[0] for p in ACCOUNT_SCOPED], ids=["positions", "orders", "pnl"]
)
@pytest.mark.parametrize("account_id", ["synthetic/id", "synthetic?id", ".."], ids=str)
def test_a_futures_account_id_that_isnt_a_uuid_raises_before_it_reaches_a_url(
    client: Client, http: HttpMock, call: Callable[[Client], object], account_id: str
):
    http.get(ACCOUNTS_URL, json=page(account(id=account_id)))

    with pytest.raises(UnreadableFieldError, match=r"^FuturesAccount\.id: "):
        call(client)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# A failure raises, never None


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_accounts_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(ACCOUNTS_URL, **reply)

    with pytest.raises(raised):
        client.load_futures_profile()


def test_a_failing_later_accounts_page_raises(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=page(account("SWAP"), next_value=NEXT_ACCOUNTS))
    http.get(NEXT_ACCOUNTS, status=503, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.load_futures_profile()


def test_a_page_without_results_raises(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, json={"accounts": [account()]})

    with pytest.raises(UnexpectedResponseError, match="results"):
        client.load_futures_profile()


def test_an_unreadable_field_raises_naming_it(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, json=page(account(rhsAccountNumber=["5SYN"])))

    with pytest.raises(UnreadableFieldError, match=r"FuturesAccount\.rhs_account_number"):
        client.load_futures_profile()


@pytest.mark.parametrize("before", [True, False], ids=["before-the-account", "after-it"])
def test_an_entry_that_isnt_an_object_raises(client: Client, http: HttpMock, before: bool):
    not_an_account: Any = "not an account"
    entries = [not_an_account, account()] if before else [account(), not_an_account]
    http.get(ACCOUNTS_URL, json=page(*entries))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": an account isn't an object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.load_futures_profile()


# Every call reads again


def test_every_call_reads_the_account_again(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, json=page(account()))
    http.get(ACCOUNTS_URL, json=page())

    assert client.load_futures_profile() is not None
    assert client.load_futures_profile() is None
    assert len(http.calls) == 2
