"""Event-contract orders on both clients.

Payloads keep the shape of Robinhood's event-contract orders answer
(``tests/futures/fixtures/event_contract_payloads.py``): ``contract_type=EVENT_CONTRACT``
and ``page_size`` sent, a ``results`` list of orders with ``orderId``, their legs and the
position effect.
"""

import inspect

import pytest

from greenrobin_stocks import (
    Client,
    EventContractOrder,
    EventContractOrderLeg,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._futures._reads.event_contract_routines import read_event_contract_orders
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.futures.fixtures.event_contract_payloads import (
    ACCOUNTS_URL,
    CONTRACT_ID,
    ORDER_ID,
    account,
    order,
    orders_url,
    page,
)
from tests.futures.support import FAILURES, Failure, sent_query, sent_requests

pytestmark = pytest.mark.unit

QUERY = {"contract_type": "EVENT_CONTRACT", "page_size": "100"}


@pytest.fixture
def event_contract_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


@pytest.mark.usefixtures("event_contract_account")
def test_the_orders_read_as_models(client: Client, http: HttpMock):
    sent = order()
    http.get(orders_url(), query=QUERY, json=page(sent))

    (found,) = client.get_all_event_contract_orders()

    assert isinstance(found, EventContractOrder)
    assert found.raw == sent
    assert found.order_id == ORDER_ID
    assert found.position_effect_at_placement_time == "OPENING"
    assert found.order_legs is not None
    (leg,) = found.order_legs
    assert isinstance(leg, EventContractOrderLeg)
    assert (leg.contract_id, leg.order_side) == (CONTRACT_ID, "BUY")
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", orders_url())]
    assert sent_query(http) == QUERY


@pytest.mark.usefixtures("event_contract_account")
def test_an_orders_id_key_stays_in_raw_as_sent(client: Client, http: HttpMock):
    http.get(orders_url(), json=page(order(orderId=None, id=ORDER_ID)))

    (found,) = client.get_all_event_contract_orders()

    assert found.order_id is None
    assert_kept_in_raw(EventContractOrder, found, {"id": ORDER_ID})


@pytest.mark.usefixtures("event_contract_account")
def test_an_account_with_no_order_reads_an_empty_list(client: Client, http: HttpMock):
    http.get(orders_url(), json=page())

    assert client.get_all_event_contract_orders() == []


def test_the_routines_parameters_are_the_state_and_the_account():
    assert list(inspect.signature(read_event_contract_orders).parameters) == ["state", "account"]


@pytest.mark.usefixtures("event_contract_account")
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_orders_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(orders_url(), **reply)

    with pytest.raises(raised):
        client.get_all_event_contract_orders()


@pytest.mark.usefixtures("event_contract_account")
def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    later = f"{orders_url()}?page=2"
    http.get(orders_url(), query=QUERY, json=page(order(), next_value=later))
    http.get(later, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.get_all_event_contract_orders()


@pytest.mark.usefixtures("event_contract_account")
def test_a_cursor_next_raises_rather_than_dropping_pages(client: Client, http: HttpMock):
    http.get(orders_url(), json=page(order(), next_value="synthetic-cursor"))

    with pytest.raises(UnexpectedResponseError, match="the next link isn't one the read follows"):
        client.get_all_event_contract_orders()


@pytest.mark.usefixtures("event_contract_account")
def test_an_unreadable_leg_raises_naming_it(client: Client, http: HttpMock):
    http.get(orders_url(), json=page(order(orderLegs=[None])))

    with pytest.raises(UnreadableFieldError, match=r"EventContractOrder\.order_legs\[0\]"):
        client.get_all_event_contract_orders()
