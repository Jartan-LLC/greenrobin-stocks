"""The stock placement docstrings: each fractional-by-quantity method names its market twin.

The ``RequestFailedError`` entry's may-have-been-placed warning is pinned whole, on every
placement, by ``test_placement_surface.py`` and ``test_tax_lots_surface.py``.
"""

import inspect
import re

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.client.reference_page_support import words

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# Each fractional-by-quantity method and the market method that places the same order.
FRACTIONAL_TWINS = {
    "order_buy_fractional_by_quantity": "order_buy_market",
    "order_sell_fractional_by_quantity": "order_sell_market",
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(("name", "twin"), FRACTIONAL_TWINS.items())
def test_each_fractional_by_quantity_docstring_names_its_market_twin(
    cls: type, name: str, twin: str
):
    text = words(inspect.getdoc(getattr(cls, name)) or "")

    assert re.search(rf"\b{twin}\b", text)
