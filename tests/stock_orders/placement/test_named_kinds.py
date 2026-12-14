"""A named method's builder call carrying a price its kind doesn't send fails before any request.

No public signature can pass such a price: each named method takes only its kind's prices. So
each case patches the ``quantity_order`` of the kind module holding the method with a wrapper that
adds the price to the method's own call, as a slip in the method's code would, on both clients.
"""

import re
from types import ModuleType
from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._stock_orders._placement import checks, market_methods, priced_methods
from greenrobin_stocks._stock_orders._placement.checks import QuantitySpec
from tests.conftest import HttpMock
from tests.stock_orders.placement.support import answer_placement, arguments, posted

pytestmark = pytest.mark.unit

# Each named method whose builder call can carry a caller price its kind doesn't send: that
# price, and the kind as the refusal words it.
UNSENT: dict[str, tuple[str, str]] = {
    "order_buy_market": ("limit_price", "market"),
    "order_sell_market": ("limit_price", "market"),
    "order_buy_fractional_by_quantity": ("limit_price", "market"),
    "order_sell_fractional_by_quantity": ("limit_price", "market"),
    "order_buy_limit": ("stop_price", "limit"),
    "order_sell_limit": ("stop_price", "limit"),
    "order_buy_stop_loss": ("limit_price", "stop-loss"),
    "order_sell_stop_loss": ("limit_price", "stop-loss"),
}


def holder(name: str) -> ModuleType:
    """The kind module whose ``quantity_order`` the method calls."""
    return market_methods if name in vars(market_methods.SyncMethods) else priced_methods


def add_to_the_builder_call(monkeypatch: pytest.MonkeyPatch, name: str, **prices: object) -> None:
    built = checks.quantity_order

    def with_prices(*positional: Any, **keywords: Any) -> QuantitySpec:
        return built(*positional, **{**keywords, **prices})

    monkeypatch.setattr(holder(name), "quantity_order", with_prices)


@pytest.mark.parametrize("name", UNSENT)
def test_a_price_the_named_kind_doesnt_send_raises_type_error_before_any_request(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, name: str
):
    unsent, words = UNSENT[name]
    refusal = f"a {words} order takes no {unsent}"
    add_to_the_builder_call(monkeypatch, name, **{unsent: "0.38"})
    answer_placement(http)

    with pytest.raises(TypeError, match=f"^{re.escape(refusal)}$"):
        getattr(client, name)(**arguments(name))

    assert http.calls == []


@pytest.mark.parametrize("name", ["order_buy_stop_limit", "order_sell_stop_limit"])
def test_a_price_the_named_kind_sends_passes_the_guard(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, name: str
):
    call = arguments(name)
    add_to_the_builder_call(monkeypatch, name, limit_price=call["limit_price"])
    answer_placement(http)

    getattr(client, name)(**call)

    assert posted(http)["price"] == call["limit_price"]
