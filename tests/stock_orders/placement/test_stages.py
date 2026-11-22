"""The package-private placement names the tax-lot sell imports, and the stages on both drivers.

Each stage runs through the harness client's ``_run``, so on the ``AsyncClient`` run the
awaiting driver runs it.
"""

import dataclasses
import time
from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, StockOrder, _stock_orders
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import bodies, checks, methods, pipeline
from greenrobin_stocks._stock_orders._placement.checks import OrderSpec, quantity_order
from greenrobin_stocks._stock_orders._placement.pipeline import (
    place_order,
    prepare_order,
    send_order,
)
from tests.conftest import HttpMock, posts
from tests.harness import HarnessRun
from tests.stock_orders.placement.support import (
    DEFAULT_URL,
    INSTRUMENT_URL,
    LISTING_REQUEST,
    PLACEMENT_REQUESTS,
    POST_REQUEST,
    SYMBOL,
    answer_instrument,
    answer_listing,
    answer_placement,
    answer_post,
    answer_quote,
    expected_timestamp,
    instrument_request,
    order_answer,
    posted,
    quote_request,
    requests,
)

pytestmark = pytest.mark.unit

REF_ID = "synthetic-ref-id"
CONTRACT: dict[str, object] = {
    **dict.fromkeys(
        (
            "Side",
            "TimeInForce",
            "Session",
            "TrailType",
            "OrderKind",
            "OrderSpec",
            "check_symbol",
            "check_positive",
            "check_choice",
            "check_quantity",
            "check_prices",
            "check_market_sell_time_in_force",
            "check_session",
            "SESSIONS",
            "TIMES_IN_FORCE",
            "quantity_order",
            "dollar_order",
            "trailing_order",
        ),
        checks,
    ),
    **dict.fromkeys(("prepare_order", "send_order", "place_order"), pipeline),
    "TAX_LOT_ORDER_FORM_VERSION": bodies,
    **dict.fromkeys(("SyncMethods", "AsyncMethods"), methods),
}


@pytest.fixture(autouse=True)
def fixed_ref_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bodies, "new_ref_id", lambda: REF_ID)


def limit_buy() -> OrderSpec:
    return quantity_order(
        SYMBOL, 10, "buy", limit_price="0.3800", time_in_force="gtc", market_hours="regular_hours"
    )


def limit_buy_body(run: HarnessRun) -> dict[str, Any]:
    """The whole body of ``limit_buy`` on the default quote, for the run's clock."""
    return {
        "account": DEFAULT_URL,
        "instrument": INSTRUMENT_URL,
        "symbol": SYMBOL,
        "ask_price": "0.3813",
        "bid_price": "0.3812",
        "bid_ask_timestamp": expected_timestamp(run.clock),
        "quantity": "10",
        "order_form_version": 4,
        "type": "limit",
        "trigger": "immediate",
        "price": "0.3800",
        "stop_price": None,
        "ref_id": REF_ID,
        "time_in_force": "gtc",
        "side": "buy",
        "market_hours": "regular_hours",
        "extended_hours": False,
    }


@pytest.mark.parametrize("name", sorted(CONTRACT))
def test_each_contract_name_is_one_object_from_the_sub_package_and_its_module(name: str):
    assert getattr(_placement, name) is getattr(CONTRACT[name], name)


@pytest.mark.parametrize("name", sorted(CONTRACT))
def test_no_contract_name_is_exported(name: str):
    for namespace in (_placement, _stock_orders):
        assert name not in namespace.__all__
    assert name not in greenrobin_stocks.__all__


def test_prepare_order_reads_the_account_instrument_and_quote_in_order_and_posts_nothing(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    body = client._run(prepare_order(client._state, limit_buy(), None))

    assert body == limit_buy_body(harness_run)
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


def test_prepare_order_returns_a_new_body_on_each_call(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    first = client._run(prepare_order(client._state, limit_buy(), None))
    first["tax_lots"] = []
    first["quantity"] = "1"
    second = client._run(prepare_order(client._state, limit_buy(), None))

    assert second == limit_buy_body(harness_run)
    assert second is not first


def test_send_order_sends_the_body_with_one_post_and_reads_the_answer(
    client: Client, http: HttpMock
):
    body: dict[str, JSONValue] = {"symbol": SYMBOL, "quantity": "1"}
    answer_post(http)

    order = client._run(send_order(client._state, body))

    assert isinstance(order, StockOrder)
    assert order.raw == order_answer()
    assert requests(http) == [POST_REQUEST]
    assert posted(http) == body


def test_place_order_prepares_then_sends(client: Client, http: HttpMock, harness_run: HarnessRun):
    answer_placement(http)

    order = client._run(place_order(client._state, limit_buy(), None))

    assert order.raw == order_answer()
    assert requests(http) == PLACEMENT_REQUESTS
    assert posted(http) == limit_buy_body(harness_run)


def test_a_kind_with_no_quoted_body_is_refused_before_any_post(client: Client, http: HttpMock):
    unknown = dataclasses.replace(limit_buy(), kind="unknown")  # pyright: ignore[reportArgumentType]
    answer_placement(http)

    with pytest.raises(ValueError, match=r"^no quoted order body is built for a 'unknown' order$"):
        client._run(place_order(client._state, unknown, None))

    assert posts(http) == []


@pytest.mark.parametrize(
    ("kind", "missing"),
    [
        ("limit", "limit_price"),
        ("stop_loss", "stop_price"),
        ("stop_limit", "limit_price"),
        ("stop_limit", "stop_price"),
    ],
)
def test_a_spec_lacking_a_price_its_kind_sends_is_refused_before_any_post(
    client: Client, http: HttpMock, kind: str, missing: str
):
    prices: dict[str, Decimal | None] = {
        "limit_price": Decimal("0.38"),
        "stop_price": Decimal("0.4"),
    }
    prices[missing] = None
    spec = dataclasses.replace(limit_buy(), kind=kind, **prices)  # pyright: ignore[reportArgumentType]
    answer_placement(http)

    with pytest.raises(ValueError, match=rf"^a '{kind}' order spec lacks its {missing}$"):
        client._run(place_order(client._state, spec, None))

    assert posts(http) == []


def test_a_spec_built_directly_for_a_total_prepares_the_matching_market_sells_body(
    client: Client, http: HttpMock
):
    total = OrderSpec(
        symbol=SYMBOL,
        side="sell",
        kind="market",
        quantity=Decimal("10.5"),
        time_in_force="gfd",
        market_hours="regular_hours",
    )
    answer_placement(http)
    client.order_sell_market(SYMBOL, "10.5")
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    body = client._run(prepare_order(client._state, total, None))

    assert body == posted(http)
    assert body["order_form_version"] == 4


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset is POSIX-only")
def test_the_bid_ask_timestamp_is_the_hosts_local_wall_time():
    # CI runs in UTC, where local and UTC times agree; a POSIX zone 5 hours behind tells them apart.
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("TZ", "EST5")
            time.tzset()
            stamp = bodies.bid_ask_timestamp(1_700_000_000.25)
    finally:
        time.tzset()

    assert stamp == "2023-11-14 17:13:20.250000"
