"""Event-contract positions (ST-002) on both clients.

Payloads keep the finding's ``## Event contracts`` ``#### positions`` shape
(``tests/futures/fixtures/event_contract_payloads.py``): ``contract_type=EVENT_CONTRACT``
and ``page_size`` sent, a ``results`` list of positions whose one shown field is
``contractId``. No quantity field is shown, so none is filtered on (operator ruling R-69
item 2).
"""

import pytest

from greenrobin_stocks import Client, EventContractPosition, UnexpectedResponseError
from tests.conftest import HttpMock
from tests.futures.fixtures.event_contract_payloads import (
    ACCOUNTS_URL,
    CONTRACT_ID,
    SECOND_ID,
    account,
    page,
    position,
    positions_url,
)
from tests.futures.support import FAILURES, Failure, sent_query, sent_requests

pytestmark = pytest.mark.unit

QUERY = {"contract_type": "EVENT_CONTRACT", "page_size": "200"}


@pytest.fixture
def event_contract_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


# AC-002-2, AC-002-2b


@pytest.mark.usefixtures("event_contract_account")
def test_the_positions_read_as_models(client: Client, http: HttpMock):
    first, second = position(), position(contractId=SECOND_ID)
    http.get(positions_url(), query=QUERY, json=page(first, second))

    found = client.get_open_event_contract_positions()

    assert all(isinstance(p, EventContractPosition) for p in found)
    assert [p.raw for p in found] == [first, second]
    assert [p.contractId for p in found] == [CONTRACT_ID, SECOND_ID]
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", positions_url())]
    assert sent_query(http) == QUERY


@pytest.mark.usefixtures("event_contract_account")
def test_an_account_with_no_position_reads_an_empty_list(client: Client, http: HttpMock):
    http.get(positions_url(), json=page())

    assert client.get_open_event_contract_positions() == []


# AC-002-6


@pytest.mark.usefixtures("event_contract_account")
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_positions_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(positions_url(), **reply)

    with pytest.raises(raised):
        client.get_open_event_contract_positions()


@pytest.mark.usefixtures("event_contract_account")
def test_a_next_the_finding_doesnt_show_raises_rather_than_dropping_pages(
    client: Client, http: HttpMock
):
    http.get(positions_url(), json=page(position(), next_value="synthetic-cursor"))

    with pytest.raises(UnexpectedResponseError, match="next link refused"):
        client.get_open_event_contract_positions()
