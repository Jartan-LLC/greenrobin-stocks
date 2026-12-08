"""Futures orders on both clients: every page, by Robinhood's cursor.

Payloads keep Robinhood's orders answer shape (``tests/futures/fixtures/futures_payloads.py``):
camelCase orders in a ``results`` list, and ``next`` a cursor token sent back as the
``cursor`` query parameter beside ``contractType=OUTRIGHT`` on every page.
"""

import datetime
import inspect
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    FuturesAccount,
    FuturesAmount,
    FuturesOrder,
    FuturesOrderLeg,
    FuturesRealizedPnl,
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._futures._reads.futures_routines import read_futures_orders
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    ACCOUNTS_URL,
    CONTRACT_ID,
    HEADER,
    LEG_ID,
    ORDER_ID,
    SECOND_ACCOUNT_ID,
    SECOND_ORDER_ID,
    account,
    order,
    orders_url,
    page,
)
from tests.futures.support import (
    FAILURES,
    Failure,
    assert_not_logged_instead,
    sent_header,
    sent_query,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

FIRST_PAGE = {"contractType": "OUTRIGHT"}
CURSOR = "c3ludGhldGljLWN1cnNvcg=="


@pytest.fixture
def futures_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


# Every page's orders as models


@pytest.mark.usefixtures("futures_account")
def test_the_orders_of_every_page_read_as_models(client: Client, http: HttpMock):
    first, second = order(), order(SECOND_ORDER_ID, orderState="CANCELLED")
    http.get(orders_url(), query=FIRST_PAGE, json=page(first, next_value=CURSOR))
    http.get(orders_url(), query={**FIRST_PAGE, "cursor": CURSOR}, json=page(second))

    found = client.get_all_futures_orders()

    assert [o.raw for o in found] == [first, second]
    assert all(isinstance(o, FuturesOrder) for o in found)
    assert [o.orderId for o in found] == [ORDER_ID, SECOND_ORDER_ID]
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", orders_url()),
        ("GET", orders_url()),
    ]
    assert sent_query(http, 1) == FIRST_PAGE
    assert sent_query(http, 2) == {**FIRST_PAGE, "cursor": CURSOR}
    assert sent_header(http, HEADER[0]) == [HEADER[1]] * 3


@pytest.mark.usefixtures("futures_account")
def test_an_orders_fields_read_exactly(client: Client, http: HttpMock):
    sent = order(quantity="0.5", averagePrice="-0.000001")
    http.get(orders_url(), json=page(sent))

    (found,) = client.get_all_futures_orders()

    assert found.orderState == "FILLED"
    assert found.positionEffectAtPlacementTime == "CLOSING"
    for name, text in (("quantity", "0.5"), ("filledQuantity", "2"), ("averagePrice", "-0.000001")):
        value = getattr(found, name)
        assert isinstance(value, Decimal)
        assert value.as_tuple() == Decimal(text).as_tuple()
    assert found.createdAt == datetime.datetime(2026, 11, 18, 14, 30, tzinfo=datetime.UTC)
    assert found.updatedAt == datetime.datetime(
        2026, 11, 18, 14, 30, 1, 250000, tzinfo=datetime.UTC
    )
    assert found.orderLegs is not None
    (leg,) = found.orderLegs
    assert isinstance(leg, FuturesOrderLeg)
    assert (leg.legId, leg.contractId, leg.orderSide, leg.contractType) == (
        LEG_ID,
        CONTRACT_ID,
        "SELL",
        "OUTRIGHT",
    )
    assert (leg.ratioQuantity, leg.averagePrice) == (Decimal(1), Decimal("6012.250000"))
    assert isinstance(found.realizedPnl, FuturesRealizedPnl)
    loss = found.realizedPnl.realizedPnl
    assert isinstance(loss, FuturesAmount)
    assert (loss.amount, loss.currency) == (Decimal("-12.500000"), "USD")
    assert str(loss.amount) == "-12.500000"
    without_fees = found.realizedPnl.realizedPnlWithoutFees
    assert without_fees is not None
    assert without_fees.amount == Decimal("-10.000000")
    for name, text in (
        ("totalFee", "2.500000"),
        ("totalCommission", "1.250000"),
        ("totalGoldSavings", "0.000000"),
    ):
        money = getattr(found, name)
        assert isinstance(money, FuturesAmount)
        assert str(money.amount) == text


# An account with no order


@pytest.mark.usefixtures("futures_account")
def test_an_account_with_no_order_reads_an_empty_list(client: Client, http: HttpMock):
    http.get(orders_url(), json=page())

    assert client.get_all_futures_orders() == []
    assert len(http.calls) == 2


# The routine takes the resolved account and no open-only flag


def test_the_routine_reads_the_orders_of_the_account_it_is_given(client: Client, http: HttpMock):
    given = build(FuturesAccount, account(id=SECOND_ACCOUNT_ID))
    http.get(orders_url(SECOND_ACCOUNT_ID), json=page(order()))

    found = client._run(read_futures_orders(client._state, given))

    assert [o.orderId for o in found] == [ORDER_ID]
    assert sent_requests(http) == [("GET", orders_url(SECOND_ACCOUNT_ID))]


def test_the_routines_parameters_are_the_state_and_the_account():
    assert list(inspect.signature(read_futures_orders).parameters) == ["state", "account"]


def test_the_routine_refuses_an_account_without_an_id(client: Client, http: HttpMock):
    given = build(FuturesAccount, account(id=None))

    with pytest.raises(
        IncompleteResponseError, match=r"^Robinhood's answer for 'futures account' has no id$"
    ):
        client._run(read_futures_orders(client._state, given))
    assert http.calls == []


# A failure raises, never None or the pages read


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_orders_read_raises(
    client: Client, http: HttpMock, failure: Failure, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)
    reply, raised = failure
    http.get(orders_url(), **reply)

    with pytest.raises(raised):
        client.get_all_futures_orders()
    assert_not_logged_instead(caplog)


@pytest.mark.usefixtures("futures_account")
def test_a_failing_later_orders_page_raises(client: Client, http: HttpMock):
    http.get(orders_url(), query=FIRST_PAGE, json=page(order(), next_value=CURSOR))
    http.get(orders_url(), query={**FIRST_PAGE, "cursor": CURSOR}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.get_all_futures_orders()


@pytest.mark.usefixtures("futures_account")
def test_a_cursor_that_isnt_text_raises(client: Client, http: HttpMock):
    http.get(orders_url(), json={"next": 7, "results": [order()]})

    with pytest.raises(UnexpectedResponseError, match="next cursor refused"):
        client.get_all_futures_orders()


@pytest.mark.usefixtures("futures_account")
def test_an_unreadable_order_field_raises_naming_it(client: Client, http: HttpMock):
    http.get(orders_url(), json=page(order(totalFee={"amount": "two", "currency": "USD"})))

    with pytest.raises(UnreadableFieldError, match=r"FuturesOrder\.totalFee\.amount"):
        client.get_all_futures_orders()


@pytest.mark.usefixtures("futures_account")
def test_every_call_reads_the_orders_again(client: Client, http: HttpMock):
    http.get(orders_url(), json=page(order()))
    http.get(orders_url(), json=page())

    assert len(client.get_all_futures_orders()) == 1
    assert client.get_all_futures_orders() == []
    assert [url for _, url in sent_requests(http)].count(orders_url()) == 2
