"""Index spreads with legs named by contract: the exact requests.

On two-chain SPX each leg's contract matches once, leg 0 on SPX's own chain and leg 1 on its
SPXW chain; the requests are each leg's index lookup in leg order, the listing and one POST.
"""

import pytest

from greenrobin_stocks import Client, OptionOrder
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    LISTING,
    SPX_SPREAD_BODY_LEGS,
    SPX_SPREAD_CHAIN_READS,
    SPX_SPREAD_LOOKUPS,
    answer_placement,
    answer_spx_contract_legs,
    order_answer,
    order_post,
    requests,
    spread_body,
    spx_contract_legs,
)

pytestmark = pytest.mark.unit


def test_a_debit_spread_on_spx_sends_each_leg_s_index_lookup_then_one_post(
    client: Client, http: HttpMock
):
    answer_spx_contract_legs(http)
    answer_placement(http)

    order = client.order_option_spread("spx", 2, "debit", "0.35", spread=spx_contract_legs())

    assert requests(http) == [
        *SPX_SPREAD_LOOKUPS,
        *SPX_SPREAD_CHAIN_READS,
        LISTING,
        order_post(spread_body(SPX_SPREAD_BODY_LEGS)),
    ]
    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()


@pytest.mark.parametrize(
    ("name", "args", "direction"),
    [
        ("order_option_spread", ("spx", 2, "credit", "0.35"), "credit"),
        ("order_option_credit_spread", ("spx", 2, "0.35"), "credit"),
        ("order_option_debit_spread", ("spx", 2, "0.35"), "debit"),
    ],
)
def test_each_spread_branch_differs_only_in_direction(
    client: Client, http: HttpMock, name: str, args: tuple[object, ...], direction: str
):
    answer_spx_contract_legs(http)
    answer_placement(http)

    getattr(client, name)(*args, spread=spx_contract_legs())

    assert requests(http) == [
        *SPX_SPREAD_LOOKUPS,
        *SPX_SPREAD_CHAIN_READS,
        LISTING,
        order_post(spread_body(SPX_SPREAD_BODY_LEGS, direction=direction)),
    ]
