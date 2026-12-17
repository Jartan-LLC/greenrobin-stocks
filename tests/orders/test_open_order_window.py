"""Both open-order reads, stock and option, send the one window's bound from the client's clock."""

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._orders.window import open_window_start
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.option_orders.history import fixtures as option
from tests.stock_orders.cancels import support as stock
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit

# Not the harness clock's default, so a read that ignored the pinned clock would show.
NOW = 1_750_000_000.5


def test_both_open_order_reads_send_the_shared_bound_at_one_clock(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    harness_run.client._state.set_clock(FakeClock(NOW))
    # Listings answer in registration order: the stock read's first, then the option read's.
    answer_listing(http)
    option.register_listing(http)
    http.get(stock.ORDERS_URL, json=stock.page())
    http.get(option.OPTION_ORDERS_URL, json=option.page())

    client.get_all_open_stock_orders()
    client.get_all_open_option_orders()

    reads = [
        (str(call.request.url.copy_with(query=None)), call.request.url.params["updated_at[gte]"])
        for call in http.calls
        if "updated_at[gte]" in call.request.url.params
    ]
    bound = open_window_start(NOW)
    assert reads == [(stock.ORDERS_URL, bound), (option.OPTION_ORDERS_URL, bound)]
    assert bound == "2024-06-15T03:06:40Z"
