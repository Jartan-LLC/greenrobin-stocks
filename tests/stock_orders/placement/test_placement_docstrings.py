"""The stock placement docstrings: the resend rule, where to look, the fractional twins.

The resend sentence is part of the may-have-been-placed safety warning, so it is pinned by its
exact phrase; the rest checks the methods a docstring must name.
"""

import inspect
import re

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._stock_orders._placement import prepare_order
from tests.client.reference_page_support import words
from tests.docstring_raises import entries
from tests.stock_orders.placement.support import METHODS

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# Every method that places a stock order, the tax-lot sell included.
PLACEMENTS = [*METHODS, "order_sell_tax_lot"]
RESEND_RULE = (
    "The order's POST is never resent after a timeout, a lost connection or any answer but a 401, "
    "which gets one resend, with the same ref_id, once the session is renewed."
)
# Where a caller reads before placing again: the open orders and the recent order history.
WHERE_TO_LOOK = ("get_all_open_stock_orders", "get_all_stock_orders")
# Each fractional-by-quantity method and the market method that places the same order.
FRACTIONAL_TWINS = {
    "order_buy_fractional_by_quantity": "order_buy_market",
    "order_sell_fractional_by_quantity": "order_sell_market",
}


def request_failed_entry(cls: type, name: str) -> str:
    return words(entries(getattr(cls, name))["RequestFailedError"])


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PLACEMENTS)
def test_each_request_failed_entry_states_the_resend_rule(cls: type, name: str):
    assert words(RESEND_RULE) in request_failed_entry(cls, name)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PLACEMENTS)
@pytest.mark.parametrize("read", WHERE_TO_LOOK)
def test_each_request_failed_entry_names_the_open_orders_and_the_order_history(
    cls: type, name: str, read: str
):
    assert re.search(rf"\b{read}\b", request_failed_entry(cls, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(("name", "twin"), FRACTIONAL_TWINS.items())
def test_each_fractional_by_quantity_docstring_names_its_market_twin(
    cls: type, name: str, twin: str
):
    text = words(inspect.getdoc(getattr(cls, name)) or "")

    assert re.search(rf"\b{twin}\b", text)


def test_prepare_order_takes_no_ref_id():
    assert "ref_id" not in inspect.signature(prepare_order).parameters
