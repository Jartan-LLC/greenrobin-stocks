"""An index spread with a leg by id emits no record from the option-order slot's loggers."""

import logging

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    SPX_CHAIN,
    SPXW_CALL,
    SPXW_CALL_2,
    SPXW_CHAIN,
    answer_by_id,
    answer_chains,
    answer_placement,
    id_leg,
)

pytestmark = pytest.mark.unit


def test_an_index_spread_with_an_id_leg_logs_nothing_of_the_slot_s_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    answer_by_id(http, SPXW_CALL)
    answer_by_id(http, SPXW_CALL_2)
    answer_chains(http, "SPX", [(SPX_CHAIN, "SPX"), (SPXW_CHAIN, "SPXW")])
    answer_placement(http)
    caplog.set_level(logging.DEBUG)

    client.order_option_spread(
        "SPX", 2, "debit", "0.35", spread=[id_leg(SPXW_CALL), id_leg(SPXW_CALL_2, "sell")]
    )

    assert caplog.records
    assert [
        record.name
        for record in caplog.records
        if record.name.startswith("greenrobin_stocks._option_orders")
    ] == []
