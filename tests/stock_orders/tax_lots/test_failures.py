"""A tax-lot sell against a refusal, a server error and a timeout on its POST.

On both clients and for each branch kind, each case answers the reads and fails the one POST;
the method raises the request path's exception, sends that POST once and waits for no retry.
Each runs inside the leak check with the listing's account numbers, their URLs and the lot ids
planted, so neither the exception nor any record carries one.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import Client, RequestRefusedError, RequestTimeoutError
from greenrobin_stocks._stock_orders._history import ORDERS_URL
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.leak_check import leak_check
from tests.stock_orders.tax_lots.support import (
    LOTS,
    PLANTED,
    SALE_REQUESTS,
    SYMBOL,
    WHOLE_LOTS,
    answer_sale,
    rejection,
    requests,
)

pytestmark = pytest.mark.unit

KINDS = [
    pytest.param({"lots": LOTS}, id="market"),
    pytest.param({"lots": WHOLE_LOTS, "limit_price": "0.3900"}, id="limit"),
]
REFUSALS = [
    pytest.param((400, rejection("synthetic: order not accepted")), id="400"),
    pytest.param((500, {"detail": "synthetic: server error"}), id="500"),
]


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("arguments", KINDS)
def test_a_refused_post_raises_robinhoods_status_and_body_after_one_post(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    arguments: dict[str, Any],
    refusal: tuple[int, dict[str, Any]],
):
    status, body = refusal
    answer_sale(http, post={"status": status, "json": body})

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    assert str(error).startswith(f"Robinhood refused: POST {ORDERS_URL}, status {status}")
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []


@pytest.mark.parametrize("arguments", KINDS)
def test_a_timed_out_post_raises_timed_out_after_one_attempt(
    client: Client, http: HttpMock, harness_run: HarnessRun, arguments: dict[str, Any]
):
    answer_sale(http, post={"body": httpx2.ReadTimeout("synthetic timeout")})

    with pytest.raises(RequestTimeoutError) as raised, leak_check(*PLANTED):
        client.order_sell_tax_lot(SYMBOL, **arguments)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, None, None)
    assert str(error).startswith(f"Timed out: POST {ORDERS_URL}")
    assert requests(http) == SALE_REQUESTS
    assert harness_run.clock.waits == []
