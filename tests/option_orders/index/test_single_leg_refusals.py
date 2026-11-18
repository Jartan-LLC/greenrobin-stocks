"""Refusals before any request, the login guard, and failed POSTs, on index orders.

CAP-004 ST-001 AC-001-5c and AC-001-5d, and ST-002 AC-002-5's POST failures, on both clients:
each refusal sends nothing, the ``indexes/`` read included; a refused, failed, timed-out or
unconnected POST raises the request path's exception after exactly one POST.
"""

from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
)
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.option_orders.index.payloads import (
    EXPIRATION,
    LISTING,
    ORDERS_URL,
    SINGLE_LEG_METHODS,
    SPX_SPREAD_LOOKUPS,
    XSP_CALL,
    answer_listing,
    answer_one_chain,
    answer_post,
    answer_spx_contract_legs,
    one_chain_lookup,
    order_posts,
    requests,
    single_leg,
    spx_contract_legs,
)

pytestmark = pytest.mark.unit

CONTRACT = {"expiration_date": EXPIRATION, "strike": "600", "option_type": "call"}

REFUSED: list[Any] = [
    pytest.param((1, "open", "debit", 0.35), CONTRACT, TypeError, "price", id="float-price"),
    pytest.param((True, "open", "debit", "0.35"), CONTRACT, TypeError, "quantity", id="bool-qty"),
    pytest.param((0, "open", "debit", "0.35"), CONTRACT, ValueError, "quantity", id="zero-qty"),
    pytest.param(("1.5", "open", "debit", "0.35"), CONTRACT, ValueError, "quantity", id="frac"),
    pytest.param(
        (1, "open", "debit", "0.35"),
        {**CONTRACT, "option_type": "both"},
        ValueError,
        "option_type",
        id="both",
    ),
    pytest.param(
        (1, "open", "credit", "0.35"), CONTRACT, ValueError, "credit_or_debit", id="buy-credit"
    ),
]


@pytest.mark.parametrize(("args", "keywords", "error", "argument"), REFUSED)
def test_a_refused_input_on_an_index_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    args: tuple[Any, ...],
    keywords: dict[str, Any],
    error: type[Exception],
    argument: str,
):
    with pytest.raises(error, match=argument):
        client.order_buy_option_limit("XSP", *args, **keywords)

    assert http.calls == []


def test_a_fractional_decimal_quantity_on_a_market_order_sends_nothing(
    client: Client, http: HttpMock
):
    with pytest.raises(ValueError, match="quantity"):
        client.order_sell_option_market("XSP", Decimal("1.5"), "close", "credit", **CONTRACT)

    assert http.calls == []


@pytest.mark.parametrize("name", SINGLE_LEG_METHODS)
def test_each_method_on_a_logged_out_client_raises_before_any_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError, match=name):
        single_leg(logged_out_client, name, XSP_CALL)

    assert http.calls == []


FAILURES: list[Any] = [
    pytest.param({"status": 400, "json": {"detail": "<synthetic>"}}, RequestRefusedError, id="400"),
    pytest.param({"status": 500, "json": {"detail": "<synthetic>"}}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="connect"),
]


@pytest.mark.parametrize("name", ["order_buy_option_limit", "order_sell_option_market"])
@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_post_of_an_index_order_raises_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    name: str,
    reply: dict[str, Any],
    error: type[RequestFailedError],
):
    answer_one_chain(http, XSP_CALL)
    answer_listing(http)
    answer_post(http, **reply)

    with pytest.raises(error) as raised:
        single_leg(client, name, XSP_CALL)

    assert (raised.value.method, raised.value.url) == ("POST", ORDERS_URL)
    assert requests(http)[:-1] == [*one_chain_lookup(XSP_CALL), LISTING]
    assert len(order_posts(http)) == 1
    assert harness_run.clock.waits == []


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_post_of_an_index_spread_raises_after_one_post(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[RequestFailedError]
):
    answer_spx_contract_legs(http)
    answer_listing(http)
    answer_post(http, **reply)

    with pytest.raises(error):
        client.order_option_spread("SPX", 2, "debit", "0.35", spread=spx_contract_legs())

    assert requests(http)[:-1] == [*SPX_SPREAD_LOOKUPS, LISTING]
    assert len(order_posts(http)) == 1
