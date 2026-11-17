"""Every stock order method against a refusal, a server error and a timeout on its POST.

On both clients, each case answers the reads and fails the one POST; the method raises the
request path's exception, sends that POST once and waits for no retry. Each runs inside the leak
check with the listing's account numbers and URLs planted, so neither the exception nor any
record carries one.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import Client, RequestRefusedError, RequestTimeoutError
from greenrobin_stocks._stock_orders._history import ORDERS_URL
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.leak_check import leak_check
from tests.stock_orders.placement.support import (
    CALLS,
    NUMBERS,
    PLACEMENT_REQUESTS,
    URLS,
    Call,
    answer_instrument,
    answer_listing,
    answer_post,
    answer_quote,
    call_ids,
    rejection,
    requests,
)

pytestmark = pytest.mark.unit

PLANTED = (*NUMBERS, *URLS)
REFUSALS = [
    pytest.param(
        (400, rejection("non-field", "synthetic: order not accepted")), id="400-non-field"
    ),
    pytest.param((400, rejection("price", "synthetic: price not accepted")), id="400-price"),
    pytest.param((500, {"detail": "synthetic: server error"}), id="500"),
]


def answer_reads(http: HttpMock) -> None:
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)


def place(client: Client, call: Call) -> None:
    name, positional, keywords = call
    getattr(client, name)(*positional, **keywords)


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_refused_post_raises_robinhoods_status_and_body_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    call: Call,
    refusal: tuple[int, dict[str, Any]],
):
    status, body = refusal
    answer_reads(http)
    answer_post(http, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    assert str(error).startswith(f"Robinhood refused: POST {ORDERS_URL}, status {status}")
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_a_timed_out_post_raises_timed_out_after_one_attempt(
    client: Client, http: HttpMock, harness_run: HarnessRun, call: Call
):
    answer_reads(http)
    answer_post(http, body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError) as raised, leak_check(*PLANTED):
        place(client, call)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, None, None)
    assert str(error).startswith(f"Timed out: POST {ORDERS_URL}")
    assert requests(http) == PLACEMENT_REQUESTS
    assert harness_run.clock.waits == []
