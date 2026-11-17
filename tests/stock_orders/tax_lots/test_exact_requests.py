"""The exact request of each tax-lot sell branch, and a five-place sub-$1 price refused.

On both clients, each branch sells two lots of ``OCGN`` on the default quote (ask ``0.381250``,
bid ``0.381249``), in the listing's marked default, listed last. Its test pins the whole list of
requests and the POST's whole body: every field is written out below, the matching sell's as
placement builds them, each caller number as the caller wrote it, the quote fields as placement
shapes them, and the lot fields.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._stock_orders._placement import bodies
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.stock_orders.tax_lots.support import (
    DEFAULT_URL,
    INSTRUMENT_URL,
    LOT_A,
    LOT_B,
    LOTS,
    SALE_REQUESTS,
    SYMBOL,
    WHOLE_LOTS,
    answer_sale,
    expected_timestamp,
    posted,
    requests,
)

pytestmark = pytest.mark.unit

REF_ID = "synthetic-ref-id-0073"
# Stands for the bid_ask_timestamp the run's fake clock gives.
STAMP = "<the run's clock>"


@pytest.fixture(autouse=True)
def fixed_ref_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bodies, "new_ref_id", lambda: REF_ID)


Branch = tuple[str, dict[str, Any], dict[str, Any]]

BRANCHES: list[Branch] = [
    # Market sell, regular hours, one fractional lot: the sub-$1 values are the ask and bid.
    (
        "market",
        {"lots": LOTS},
        {
            "account": DEFAULT_URL,
            "instrument": INSTRUMENT_URL,
            "symbol": "OCGN",
            "ask_price": "0.3813",
            "bid_price": "0.3812",
            "bid_ask_timestamp": STAMP,
            "quantity": "10.5",
            "order_form_version": 7,
            "type": "market",
            "trigger": "immediate",
            "ref_id": REF_ID,
            "time_in_force": "gfd",
            "side": "sell",
            "market_hours": "regular_hours",
            "extended_hours": False,
            "tax_lot_selection_type": "custom",
            "tax_lots": [
                {"open_lot_id": LOT_A, "quantity": "10"},
                {"open_lot_id": LOT_B, "quantity": "0.5"},
            ],
            "position_effect": "close",
            "estimated_fees": [],
            "estimated_total_fee": "0.00",
        },
    ),
    # Limit sells, two whole lots, in each session: the sub-$1 value is the limit price.
    *(
        (
            f"limit-{session}",
            {"lots": WHOLE_LOTS, "limit_price": "0.3900", "market_hours": session},
            {
                "account": DEFAULT_URL,
                "instrument": INSTRUMENT_URL,
                "symbol": "OCGN",
                "ask_price": "0.3813",
                "bid_price": "0.3812",
                "bid_ask_timestamp": STAMP,
                "quantity": "15",
                "order_form_version": 7,
                "type": "limit",
                "trigger": "immediate",
                "price": "0.3900",
                "stop_price": None,
                "ref_id": REF_ID,
                "time_in_force": "gfd",
                "side": "sell",
                "market_hours": session,
                "extended_hours": extended,
                "tax_lot_selection_type": "custom",
                "tax_lots": [
                    {"open_lot_id": LOT_A, "quantity": "10"},
                    {"open_lot_id": LOT_B, "quantity": "5"},
                ],
                "position_effect": "close",
                "estimated_fees": [],
                "estimated_total_fee": "0.00",
            },
        )
        for session, extended in (
            ("regular_hours", False),
            ("extended_hours", True),
            ("all_day_hours", True),
        )
    ),
]
BRANCH_PARAMS = [pytest.param(branch, id=branch[0]) for branch in BRANCHES]

# A sub-$1 price with a fifth decimal place: off the 4-place increment.
FIVE_PLACES = "0.37733"
LIMIT_BRANCHES = [
    pytest.param(arguments, id=label)
    for label, arguments, _ in BRANCHES
    if "limit_price" in arguments
]


def with_timestamp(body: dict[str, Any], run: HarnessRun) -> dict[str, Any]:
    stamp = expected_timestamp(run.clock)
    return {field: stamp if value == STAMP else value for field, value in body.items()}


def test_the_matrix_has_the_four_branches():
    assert [label for label, _, _ in BRANCHES] == [
        "market",
        "limit-regular_hours",
        "limit-extended_hours",
        "limit-all_day_hours",
    ]


@pytest.mark.parametrize("branch", BRANCH_PARAMS)
def test_each_branch_sends_the_reads_then_one_post_with_exactly_this_body(
    client: Client, http: HttpMock, harness_run: HarnessRun, branch: Branch
):
    _, arguments, body = branch
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, **arguments)

    assert requests(http) == SALE_REQUESTS
    assert posted(http) == with_timestamp(body, harness_run)


@pytest.mark.parametrize("arguments", LIMIT_BRANCHES)
def test_a_five_place_sub_dollar_limit_price_is_refused_and_nothing_is_sent(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    answer_sale(http)
    refused: dict[str, Any] = {**arguments, "limit_price": FIVE_PLACES}

    with pytest.raises(ValueError, match=r"^limit_price") as raised:
        client.order_sell_tax_lot(SYMBOL, **refused)

    assert str(raised.value) == (
        f"limit_price is {FIVE_PLACES}, but prices below $1 take at most 4 decimal places"
    )
    assert http.calls == []
