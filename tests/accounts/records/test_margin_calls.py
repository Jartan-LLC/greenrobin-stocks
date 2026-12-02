"""Every margin call, every page, or one stock's after one lookup.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent, in order.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    MarginCall,
    RequestRefusedError,
    UnknownSymbolError,
)
from tests.accounts.records.lot_support import (
    INSTRUMENT_ID,
    INSTRUMENT_REQUEST,
    INSTRUMENTS,
    MARGIN_CALLS,
    SYMBOL,
    answer_instrument,
)
from tests.accounts.records.support import answer_pages, get, load, page_link, sent
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

CALLS = [{"id": f"MC-{n}", "amount": f"{n}.25", "state": "open"} for n in (1, 2, 3)]


def test_the_captured_answer_gives_no_margin_call(client: Client, http: HttpMock):
    http.get(MARGIN_CALLS, query={}, json=load("margin_calls"))

    assert client.get_margin_calls() == []
    assert sent(http) == [get(MARGIN_CALLS)]


def test_two_pages_give_both_pages_calls_in_order(client: Client, http: HttpMock):
    answer_pages(http, MARGIN_CALLS, CALLS[:2], CALLS[2:])

    result = client.get_margin_calls()

    assert all(isinstance(call, MarginCall) for call in result)
    assert [call.raw for call in result] == CALLS
    assert sent(http) == [get(MARGIN_CALLS), get(MARGIN_CALLS, cursor="page2")]


def test_a_failed_second_page_raises_with_no_partial_list(client: Client, http: HttpMock):
    http.get(MARGIN_CALLS, json={"next": page_link(MARGIN_CALLS), "results": CALLS})
    http.get(page_link(MARGIN_CALLS), status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.get_margin_calls()

    assert len(http.calls) == 2


def test_a_symbol_is_looked_up_once_then_its_calls_are_read(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_pages(http, MARGIN_CALLS, CALLS[:1], equity_instrument_id=INSTRUMENT_ID)

    result = client.get_margin_calls(symbol=" abcd ")

    assert [call.raw for call in result] == CALLS[:1]
    assert sent(http) == [INSTRUMENT_REQUEST, get(MARGIN_CALLS, equity_instrument_id=INSTRUMENT_ID)]


def test_an_unknown_symbol_raises_and_sends_no_margin_call_request(client: Client, http: HttpMock):
    answer_instrument(http, known=False)

    with pytest.raises(UnknownSymbolError) as excinfo:
        client.get_margin_calls(symbol=SYMBOL)

    assert excinfo.value.symbol == SYMBOL
    assert sent(http) == [INSTRUMENT_REQUEST]


def test_an_instrument_with_no_id_raises_and_sends_no_margin_call_request(
    client: Client, http: HttpMock
):
    answer = load("instrument")
    answer["results"][0]["id"] = None
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=answer)

    with pytest.raises(IncompleteResponseError):
        client.get_margin_calls(symbol=SYMBOL)

    assert sent(http) == [INSTRUMENT_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("   ", ValueError, id="whitespace"),
        pytest.param("AB,CD", ValueError, id="comma"),
        pytest.param(5, TypeError, id="int"),
    ],
)
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^symbol "):
        client.get_margin_calls(symbol=value)

    assert http.calls == []
