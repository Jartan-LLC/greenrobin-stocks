"""The package-private placement names the tax-lot sell imports, and the stages on both drivers.

Each stage that reads or sends runs through the harness's ``run_routine``, so on the
``AsyncClient`` run the awaiting driver runs it.
"""

import dataclasses
import json
import time
import types
import typing
from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, RequestRefusedError, StockOrder, StockQuote, _stock_orders
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import (
    bodies,
    checks,
    pipeline,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    DollarSpec,
    LimitSpec,
    MarketSpec,
    OrderSpec,
    Side,
    StopLimitSpec,
    StopLossSpec,
    TrailingSpec,
    quantity_order,
)
from greenrobin_stocks._stock_orders._placement.pipeline import (
    place_order,
    prepare_order,
    send_order,
)
from tests.conftest import HttpMock, posts
from tests.harness import HarnessRun, run_routine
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
    quote,
    quote_request,
    requests,
)

pytestmark = pytest.mark.unit

REF_ID = "synthetic-ref-id"
CONTRACT: dict[str, object] = {
    **dict.fromkeys(
        ("Asked", "Numbers", "MarketSpec", "LimitSpec", "check_order", "check_positive"),
        checks,
    ),
    **dict.fromkeys(("prepare_order", "send_order"), pipeline),
}
# The mixins, which the sub-package defines from its order-kind modules'.
MIXINS = ("SyncMethods", "AsyncMethods")
# The slot names every sub-package binds beside its contract.
SLOT_NAMES = {"CLIENT_DOC", "__all__", *MIXINS}


def limit_buy() -> OrderSpec:
    return quantity_order(
        SYMBOL, 10, "buy", limit_price="0.3800", time_in_force="gtc", market_hours="regular_hours"
    )


def limit_buy_body(run: HarnessRun, ref_id: str) -> dict[str, Any]:
    """The whole body of ``limit_buy`` on the default quote, for the run's clock, in sent order."""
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
        "ref_id": ref_id,
        "time_in_force": "gtc",
        "side": "buy",
        "market_hours": "regular_hours",
        "extended_hours": False,
    }


@pytest.mark.parametrize("name", sorted(CONTRACT))
def test_each_contract_name_is_one_object_from_the_sub_package_and_its_module(name: str):
    assert getattr(_placement, name) is getattr(CONTRACT[name], name)


def test_the_sub_package_binds_only_the_contract_names():
    bound = {
        name
        for name, value in vars(_placement).items()
        if not name.startswith("__") and not isinstance(value, types.ModuleType)
    }
    assert bound - SLOT_NAMES == set(CONTRACT)


@pytest.mark.parametrize("name", sorted([*CONTRACT, *MIXINS]))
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

    body = run_routine(client, prepare_order(client._state, limit_buy(), None, ref_id=REF_ID))

    assert json.dumps(body) == json.dumps(limit_buy_body(harness_run, REF_ID))
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


def test_prepare_order_returns_a_new_body_on_each_call(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    first = run_routine(client, prepare_order(client._state, limit_buy(), None, ref_id=REF_ID))
    first["tax_lots"] = []
    first["quantity"] = "1"
    second = run_routine(client, prepare_order(client._state, limit_buy(), None, ref_id=REF_ID))

    assert second == limit_buy_body(harness_run, REF_ID)
    assert second is not first


def test_send_order_sends_the_body_with_one_post_and_reads_the_answer(
    client: Client, http: HttpMock
):
    body: dict[str, JSONValue] = {"symbol": SYMBOL, "quantity": "1", "ref_id": REF_ID}
    answer_post(http)

    order = run_routine(client, send_order(client._state, body))

    assert isinstance(order, StockOrder)
    assert order.raw == order_answer()
    assert requests(http) == [POST_REQUEST]
    assert posted(http) == body


def test_send_order_names_the_ref_id_its_body_carries_on_a_failed_post(
    client: Client, http: HttpMock
):
    body: dict[str, JSONValue] = {"symbol": SYMBOL, "quantity": "1", "ref_id": REF_ID}
    answer_post(http, status=502, body="synthetic gateway page")

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, send_order(client._state, body))

    assert raised.value.ref_id == REF_ID
    assert requests(http) == [POST_REQUEST]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"symbol": SYMBOL, "quantity": "1"}, id="no-ref-id"),
        pytest.param({"symbol": SYMBOL, "quantity": "1", "ref_id": 1}, id="int-ref-id"),
    ],
)
def test_send_order_refuses_a_body_without_a_str_ref_id_before_any_request(
    client: Client, http: HttpMock, body: dict[str, JSONValue]
):
    with pytest.raises(
        TypeError,
        match=(
            r"^the order body's ref_id isn't a str; this is a bug in greenrobin-stocks: report it "
            r"at https://github\.com/Jartan-LLC/greenrobin-stocks/issues$"
        ),
    ):
        run_routine(client, send_order(client._state, body))

    assert requests(http) == []


def test_place_order_prepares_then_sends(client: Client, http: HttpMock, harness_run: HarnessRun):
    answer_placement(http)

    order = run_routine(client, place_order(client._state, limit_buy(), None, ref_id=REF_ID))

    sent = posted(http)
    assert order.raw == order_answer()
    assert requests(http) == PLACEMENT_REQUESTS
    assert sent == limit_buy_body(harness_run, REF_ID)


def test_build_body_gives_equal_bodies_for_one_spec_reads_and_ref_id():
    reads = bodies.Reads(
        account_url=DEFAULT_URL,
        instrument_url=INSTRUMENT_URL,
        tick=None,
        quote=build(StockQuote, quote()),
        now=1_700_000_000.25,
    )

    first = bodies.build_body(limit_buy(), reads, ref_id=REF_ID)
    second = bodies.build_body(limit_buy(), reads, ref_id=REF_ID)

    assert first == second
    assert first is not second
    assert first["ref_id"] == REF_ID


@pytest.mark.parametrize("version", [4, 6])
@pytest.mark.parametrize("side", ["buy", "sell"])
def test_a_dollar_orders_body_sends_its_own_order_form_version_whatever_is_passed(
    side: Side, version: int
):
    reads = bodies.Reads(
        account_url=DEFAULT_URL,
        instrument_url=INSTRUMENT_URL,
        tick=None,
        quote=build(StockQuote, quote()),
        now=1_700_000_000.25,
    )
    spec = DollarSpec(
        symbol=SYMBOL,
        side=side,
        amount_in_dollars=Decimal("1.5"),
        time_in_force="gfd",
        market_hours="regular_hours",
    )

    body = bodies.build_body(spec, reads, ref_id=REF_ID, order_form_version=version)

    assert body["order_form_version"] == 7
    assert body["dollar_based_amount"] == {"amount": "1.5", "currency_code": "USD"}


# One valid spec of each kind on the default quote, and the type and trigger its body sends.
SPECS: list[tuple[OrderSpec, str, str]] = [
    (
        MarketSpec(
            symbol=SYMBOL,
            side="buy",
            quantity=Decimal(10),
            time_in_force="gfd",
            market_hours="regular_hours",
        ),
        "limit",
        "immediate",
    ),
    (
        DollarSpec(
            symbol=SYMBOL,
            side="buy",
            amount_in_dollars=Decimal(1),
            time_in_force="gfd",
            market_hours="regular_hours",
        ),
        "market",
        "immediate",
    ),
    (
        LimitSpec(
            symbol=SYMBOL,
            side="buy",
            quantity=Decimal(10),
            limit_price=Decimal("0.3800"),
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
        "limit",
        "immediate",
    ),
    (
        StopLossSpec(
            symbol=SYMBOL,
            side="buy",
            quantity=Decimal(10),
            stop_price=Decimal("0.4"),
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
        "market",
        "stop",
    ),
    (
        StopLimitSpec(
            symbol=SYMBOL,
            side="buy",
            quantity=Decimal(10),
            limit_price=Decimal("0.41"),
            stop_price=Decimal("0.4"),
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
        "limit",
        "stop",
    ),
    (
        TrailingSpec(
            symbol=SYMBOL,
            side="sell",
            quantity=Decimal(10),
            trail_amount=Decimal(50),
            trail_type="percentage",
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
        "market",
        "stop",
    ),
]


def test_the_specs_cover_every_order_spec_type():
    assert [type(spec) for spec, _, _ in SPECS] == list(typing.get_args(OrderSpec))


@pytest.mark.parametrize(
    ("spec", "order_type", "trigger"),
    [pytest.param(*case, id=type(case[0]).__name__) for case in SPECS],
)
def test_every_order_spec_type_prepares_its_kinds_body(
    client: Client, http: HttpMock, spec: OrderSpec, order_type: str, trigger: str
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    body = run_routine(client, prepare_order(client._state, spec, None, ref_id=REF_ID))

    assert (body["symbol"], body["side"], body["type"], body["trigger"]) == (
        SYMBOL,
        spec.side,
        order_type,
        trigger,
    )
    assert posts(http) == []


@pytest.mark.parametrize(
    ("spec", "missing"),
    [
        pytest.param(spec, field.name, id=f"{type(spec).__name__}-{field.name}")
        for spec, _, _ in SPECS
        for field in dataclasses.fields(spec)
    ],
)
def test_a_spec_type_built_without_a_field_its_kind_sends_raises_type_error(
    spec: OrderSpec, missing: str
):
    given = {
        field.name: getattr(spec, field.name)
        for field in dataclasses.fields(spec)
        if field.name != missing
    }

    with pytest.raises(TypeError, match=rf"missing 1 required keyword-only argument: '{missing}'$"):
        type(spec)(**given)


def test_a_spec_built_directly_for_a_total_prepares_the_matching_market_sells_body(
    client: Client, http: HttpMock
):
    total = MarketSpec(
        symbol=SYMBOL,
        side="sell",
        quantity=Decimal("10.5"),
        time_in_force="gfd",
        market_hours="regular_hours",
    )
    answer_placement(http)
    client.order_sell_market(SYMBOL, "10.5")
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)

    sent = posted(http)

    body = run_routine(client, prepare_order(client._state, total, None, ref_id=REF_ID))

    assert body == {**sent, "ref_id": REF_ID}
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
