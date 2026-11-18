"""Futures positions and P&L (ST-002) on both clients.

Payloads keep the finding's ``#### positions`` and ``#### P&L`` shapes
(``tests/futures/fixtures/futures_payloads.py``). Neither shows a field: every source keeps
a position raw, and the P&L read's body isn't shown, so both models hold ``.raw`` only, and
no quantity filter is applied (operator ruling R-69 items 2 and 4).
"""

import pytest

from greenrobin_stocks import (
    Client,
    FuturesPnl,
    FuturesPosition,
    RequestRefusedError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    ACCOUNTS_URL,
    HEADER,
    account,
    page,
    pnl,
    pnl_url,
    position,
    positions_url,
)
from tests.futures.support import FAILURES, Failure, sent_header, sent_query, sent_requests

pytestmark = pytest.mark.unit

NEXT_POSITIONS = f"{positions_url()}?cursor=synthetic-page-2"


@pytest.fixture
def futures_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


# AC-002-2, AC-002-2c: every page's positions, none dropped


@pytest.mark.usefixtures("futures_account")
def test_the_positions_of_every_page_read_as_models(client: Client, http: HttpMock):
    first, second, zero = (
        position(),
        position(syntheticQuantity="3"),
        position(syntheticQuantity="0"),
    )
    http.get(positions_url(), query={}, json=page(first, second, next_value=NEXT_POSITIONS))
    http.get(NEXT_POSITIONS, json=page(zero))

    found = client.get_open_futures_positions()

    assert all(isinstance(p, FuturesPosition) for p in found)
    assert [p.raw for p in found] == [first, second, zero]
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", positions_url()),
        ("GET", positions_url()),
    ]
    assert sent_query(http, 1) == {}
    assert sent_header(http, HEADER[0]) == [HEADER[1]] * 3


# AC-002-2b: an account with no position


@pytest.mark.usefixtures("futures_account")
def test_an_account_with_no_position_reads_an_empty_list(client: Client, http: HttpMock):
    http.get(positions_url(), json=page())

    assert client.get_open_futures_positions() == []


# AC-002-6: a failure raises, never the pages read


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_positions_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(positions_url(), **reply)

    with pytest.raises(raised):
        client.get_open_futures_positions()


@pytest.mark.usefixtures("futures_account")
def test_a_failing_later_positions_page_raises(client: Client, http: HttpMock):
    http.get(positions_url(), query={}, json=page(position(), next_value=NEXT_POSITIONS))
    http.get(NEXT_POSITIONS, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.get_open_futures_positions()


@pytest.mark.usefixtures("futures_account")
def test_a_position_that_isnt_an_object_raises(client: Client, http: HttpMock):
    http.get(positions_url(), json={"next": None, "results": ["not a position"]})

    with pytest.raises(UnreadableFieldError, match="FuturesPosition"):
        client.get_open_futures_positions()


# AC-002-4: the P&L read, a model holding .raw


@pytest.mark.usefixtures("futures_account")
def test_the_pnl_reads_as_a_model_holding_the_answer(client: Client, http: HttpMock):
    sent = pnl()
    http.get(pnl_url(), json=sent)

    found = client.get_futures_pnl()

    assert isinstance(found, FuturesPnl)
    assert found.raw == sent
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", pnl_url())]
    assert sent_query(http) == {}
    assert sent_header(http, HEADER[0]) == [HEADER[1]] * 2


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_pnl_read_raises(client: Client, http: HttpMock, failure: Failure):
    reply, raised = failure
    http.get(pnl_url(), **reply)

    with pytest.raises(raised):
        client.get_futures_pnl()


@pytest.mark.usefixtures("futures_account")
def test_a_pnl_answer_that_isnt_an_object_raises(client: Client, http: HttpMock):
    http.get(pnl_url(), json=["not", "an", "object"])

    with pytest.raises(UnreadableFieldError, match="FuturesPnl"):
        client.get_futures_pnl()


@pytest.mark.usefixtures("futures_account")
def test_every_call_reads_the_pnl_again(client: Client, http: HttpMock):
    http.get(pnl_url(), json=pnl())
    http.get(pnl_url(), status=500, json={"detail": "synthetic"})

    assert client.get_futures_pnl() is not None
    with pytest.raises(RequestRefusedError):
        client.get_futures_pnl()
    assert len(http.calls) == 4
