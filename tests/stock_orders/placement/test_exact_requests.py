"""The exact request of every stock order branch, and a five-place sub-$1 price refused.

On both clients, each branch places one order of ``OCGN`` on the default quote (ask
``0.381250``, bid ``0.381249``, last trade ``0.3811``), in the listing's marked default, listed
last. Its test pins the whole list of requests and the POST's whole body: every field is written
out below, each caller number as the caller wrote it and each computed number as placement
shapes it.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._stock_orders._placement import bodies
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.stock_orders.placement.support import (
    DEFAULT_URL,
    INSTRUMENT_URL,
    PLACEMENT_REQUESTS,
    SYMBOL,
    answer_placement,
    expected_timestamp,
    posted,
    requests,
)

pytestmark = pytest.mark.unit

REF_ID = "synthetic-ref-id-0001"
# Stands for the bid_ask_timestamp the run's fake clock gives.
STAMP = "<the run's clock>"


@pytest.fixture(autouse=True)
def fixed_ref_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bodies, "new_ref_id", lambda: REF_ID)


Branch = tuple[str, str, dict[str, object], dict[str, Any]]

BRANCHES: list[Branch] = [
    # Market and fractional orders, regular hours: the sub-$1 value is the ask or bid.
    (
        "buy-market",
        "order_buy_market",
        {"symbol": SYMBOL, "quantity": 10},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "immediate",
            "price": "0.3813",
            "preset_percent_limit": "0.05",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "sell-market",
        "order_sell_market",
        {"symbol": SYMBOL, "quantity": 10},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "immediate",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "buy-fractional-by-quantity",
        "order_buy_fractional_by_quantity",
        {"symbol": SYMBOL, "quantity": "0.5"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "0.5",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "immediate",
            "price": "0.3813",
            "preset_percent_limit": "0.05",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "sell-fractional-by-quantity",
        "order_sell_fractional_by_quantity",
        {"symbol": SYMBOL, "quantity": "0.5"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "0.5",
            "order_form_version": 4,
            "type": "market",
            "trigger": "immediate",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        # 1 / 0.381250 rounded up to 6 places: 2.622951 x 0.381250 = 1.00000006875.
        "buy-fractional-by-price",
        "order_buy_fractional_by_price",
        {"symbol": SYMBOL, "amount_in_dollars": "1"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "2.622951",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "immediate",
            "price": "0.3813",
            "preset_percent_limit": "0.05",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        # 1 / 0.381249 (the bid) rounded up to 6 places: 2.622958 x 0.381249 = 1.000000114542.
        "sell-fractional-by-price",
        "order_sell_fractional_by_price",
        {"symbol": SYMBOL, "amount_in_dollars": "1"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "2.622958",
            "order_form_version": 4,
            "type": "market",
            "trigger": "immediate",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    # Limit orders in each session: the sub-$1 value is the limit price.
    *(
        (
            f"buy-limit-{session}",
            "order_buy_limit",
            {
                "symbol": SYMBOL,
                "quantity": 10,
                "limit_price": "0.3773",
                "market_hours": session,
            },
            {
                "account": DEFAULT_URL,
                "instrument": INSTRUMENT_URL,
                "symbol": "OCGN",
                "ask_price": "0.3813",
                "bid_price": "0.3812",
                "bid_ask_timestamp": STAMP,
                "quantity": "10",
                "order_form_version": 4,
                "type": "limit",
                "trigger": "immediate",
                "price": "0.3773",
                "stop_price": None,
                "ref_id": REF_ID,
                "time_in_force": "gfd",
                "side": "buy",
                "market_hours": session,
                "extended_hours": extended,
            },
        )
        for session, extended in (
            ("regular_hours", False),
            ("extended_hours", True),
            ("all_day_hours", True),
        )
    ),
    *(
        (
            f"sell-limit-{session}",
            "order_sell_limit",
            {
                "symbol": SYMBOL,
                "quantity": 10,
                "limit_price": "0.3900",
                "market_hours": session,
            },
            {
                "account": DEFAULT_URL,
                "instrument": INSTRUMENT_URL,
                "symbol": "OCGN",
                "ask_price": "0.3813",
                "bid_price": "0.3812",
                "bid_ask_timestamp": STAMP,
                "quantity": "10",
                "order_form_version": 4,
                "type": "limit",
                "trigger": "immediate",
                "price": "0.3900",
                "stop_price": None,
                "ref_id": REF_ID,
                "time_in_force": "gfd",
                "side": "sell",
                "market_hours": session,
                "extended_hours": extended,
            },
        )
        for session, extended in (
            ("regular_hours", False),
            ("extended_hours", True),
            ("all_day_hours", True),
        )
    ),
    # Stop-loss and stop-limit orders, regular hours: the caller's prices are sub-$1.
    (
        "buy-stop-loss",
        "order_buy_stop_loss",
        {"symbol": SYMBOL, "quantity": 10, "stop_price": "0.4"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "stop",
            "price": "0.4",
            "stop_price": "0.4",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "sell-stop-loss",
        "order_sell_stop_loss",
        {"symbol": SYMBOL, "quantity": 10, "stop_price": "0.3701"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "stop",
            "stop_price": "0.3701",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "buy-stop-limit",
        "order_buy_stop_limit",
        {"symbol": SYMBOL, "quantity": 10, "limit_price": "0.4101", "stop_price": "0.40"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "stop",
            "price": "0.4101",
            "stop_price": "0.40",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "sell-stop-limit",
        "order_sell_stop_limit",
        {"symbol": SYMBOL, "quantity": 10, "limit_price": "0.36", "stop_price": "0.3699"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "stop",
            "price": "0.36",
            "stop_price": "0.3699",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    # Trailing stops on the last trade price 0.3811. A 50% trail: the sell's stop is
    # 0.19055 rounded up, the buy's 0.57165 rounded down, the buy's limit 0.5716 x 1.05 =
    # 0.600180 rounded up. A 0.0500 trail: stops 0.3311 and 0.4311, the buy's limit
    # 0.4311 x 1.05 = 0.452655 rounded up. No quote fields and no order_form_version.
    *(
        (
            f"{name}-{side_value}-{label}",
            name,
            {"symbol": SYMBOL, "quantity": 10, **side, "trail_amount": trail, **trail_type},
            {
                "account": DEFAULT_URL,
                "instrument": INSTRUMENT_URL,
                "symbol": "OCGN",
                "quantity": "10",
                "type": "market",
                "trigger": "stop",
                **prices,
                "trailing_peg": peg,
                "ref_id": REF_ID,
                "time_in_force": "gfd",
                "side": side_value,
                "market_hours": "regular_hours",
                "extended_hours": False,
            },
        )
        for name, side, side_value in (
            ("order_buy_trailing_stop", {}, "buy"),
            ("order_sell_trailing_stop", {}, "sell"),
            ("order_trailing_stop", {"side": "buy"}, "buy"),
            ("order_trailing_stop", {"side": "sell"}, "sell"),
        )
        for label, trail, trail_type, peg, prices in (
            (
                "percentage",
                "50",
                {"trail_type": "percentage"},
                {"type": "percentage", "percentage": "50"},
                (
                    {"stop_price": "0.5716", "price": "0.6002"}
                    if side_value == "buy"
                    else {"stop_price": "0.1906"}
                ),
            ),
            (
                "amount",
                "0.0500",
                {"trail_type": "amount"},
                {"type": "price", "price": {"amount": "0.0500", "currency_code": "USD"}},
                (
                    {"stop_price": "0.4311", "price": "0.4527"}
                    if side_value == "buy"
                    else {"stop_price": "0.3311"}
                ),
            ),
        )
    ),
    # The generic order: each price given or quoted is sub-$1.
    (
        "order-market-buy",
        "order",
        {"symbol": SYMBOL, "quantity": 10, "side": "buy"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "immediate",
            "price": "0.3813",
            "preset_percent_limit": "0.05",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "order-market-sell-gfd",
        "order",
        {"symbol": SYMBOL, "quantity": 10, "side": "sell", "time_in_force": "gfd"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "immediate",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    *(
        (
            f"order-limit-{session}",
            "order",
            {
                "symbol": SYMBOL,
                "quantity": 10,
                "side": "buy",
                "limit_price": "0.0001",
                "market_hours": session,
            },
            {
                "account": DEFAULT_URL,
                "instrument": INSTRUMENT_URL,
                "symbol": "OCGN",
                "ask_price": "0.3813",
                "bid_price": "0.3812",
                "bid_ask_timestamp": STAMP,
                "quantity": "10",
                "order_form_version": 4,
                "type": "limit",
                "trigger": "immediate",
                "price": "0.0001",
                "stop_price": None,
                "ref_id": REF_ID,
                "time_in_force": "gfd",
                "side": "buy",
                "market_hours": session,
                "extended_hours": extended,
            },
        )
        for session, extended in (
            ("regular_hours", False),
            ("extended_hours", True),
            ("all_day_hours", True),
        )
    ),
    (
        "order-stop-loss-buy",
        "order",
        {"symbol": SYMBOL, "quantity": 10, "side": "buy", "stop_price": "0.9999"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "stop",
            "price": "0.9999",
            "stop_price": "0.9999",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "order-stop-loss-sell",
        "order",
        {"symbol": SYMBOL, "quantity": 10, "side": "sell", "stop_price": "0.005"},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "market",
            "trigger": "stop",
            "stop_price": "0.005",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "order-stop-limit-buy",
        "order",
        {
            "symbol": SYMBOL,
            "quantity": 10,
            "side": "buy",
            "limit_price": "0.4200",
            "stop_price": "0.41",
        },
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "stop",
            "price": "0.4200",
            "stop_price": "0.41",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "buy",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
    (
        "order-stop-limit-sell",
        "order",
        {
            "symbol": SYMBOL,
            "quantity": 10,
            "side": "sell",
            "limit_price": "0.35",
            "stop_price": "0.3600",
        },
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10",
            "order_form_version": 4,
            "type": "limit",
            "trigger": "stop",
            "price": "0.35",
            "stop_price": "0.3600",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
        },
    ),
]
BRANCH_PARAMS = [pytest.param(branch, id=branch[0]) for branch in BRANCHES]

PRICE_ARGUMENTS = ("limit_price", "stop_price")
# A sub-$1 price with a fifth decimal place: off the 4-place increment.
FIVE_PLACES = "0.37733"

REFUSALS = [
    pytest.param(name, {**args, argument: FIVE_PLACES}, argument, id=f"{label}-{argument}")
    for label, name, args, _ in BRANCHES
    for argument in PRICE_ARGUMENTS
    if argument in args
]


def with_timestamp(body: dict[str, Any], run: HarnessRun) -> dict[str, Any]:
    stamp = expected_timestamp(run.clock)
    return {field: stamp if value == STAMP else value for field, value in body.items()}


def test_the_matrix_has_one_distinct_branch_per_row():
    labels = [label for label, _, _, _ in BRANCHES]

    assert len(set(labels)) == len(labels) == 33


@pytest.mark.parametrize("branch", BRANCH_PARAMS)
def test_each_branch_sends_the_reads_then_one_post_with_exactly_this_body(
    client: Client, http: HttpMock, harness_run: HarnessRun, branch: Branch
):
    _, name, arguments, body = branch
    answer_placement(http)

    getattr(client, name)(**arguments)

    assert requests(http) == PLACEMENT_REQUESTS
    assert posted(http) == with_timestamp(body, harness_run)


@pytest.mark.parametrize(("name", "arguments", "argument"), REFUSALS)
def test_a_five_place_sub_dollar_price_is_refused_and_nothing_is_sent(
    client: Client, http: HttpMock, name: str, arguments: dict[str, object], argument: str
):
    answer_placement(http)

    with pytest.raises(
        ValueError, match=r"prices below \$1 take at most 4 decimal places"
    ) as raised:
        getattr(client, name)(**arguments)

    assert str(raised.value).startswith(f"{argument} is {FIVE_PLACES}, but")
    assert http.calls == []
