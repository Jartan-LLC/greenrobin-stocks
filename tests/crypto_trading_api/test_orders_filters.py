"""The order list's filters: one typed value that checks them and writes the list's query.

``OrderFilters`` holds exactly the filters ``get_all_crypto_api_orders`` takes, so no filter the
method passes goes unread and none can be named that the query doesn't know. What each filter
sends, and how each is refused, is proven through the method in ``test_orders_list.py``.
"""

import dataclasses
import inspect
import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._crypto_trading_api import order_reads
from greenrobin_stocks._crypto_trading_api.order_reads import OrderFilters

pytestmark = pytest.mark.unit


def keyword_parameters(method: Callable[..., Any]) -> list[str]:
    """Return the names of ``method``'s keyword-only parameters, in signature order."""
    parameters = inspect.signature(method).parameters.values()
    return [p.name for p in parameters if p.kind is inspect.Parameter.KEYWORD_ONLY]


@pytest.mark.parametrize(
    "method",
    [Client.get_all_crypto_api_orders, AsyncClient.get_all_crypto_api_orders],
    ids=["Client", "AsyncClient"],
)
def test_the_fields_are_the_list_methods_keyword_parameters_in_order(method: Callable[..., Any]):
    fields = [field.name for field in dataclasses.fields(OrderFilters)]

    assert fields == keyword_parameters(method)
    assert fields  # the method takes filters, so an empty match proves nothing


def test_every_filter_defaults_to_none_and_none_sends_no_query():
    filters = OrderFilters()

    assert all(getattr(filters, field.name) is None for field in dataclasses.fields(filters))
    assert filters.query() == {}


def test_a_filter_name_it_doesnt_hold_is_a_type_error():
    with pytest.raises(TypeError, match="'created_at_begin'"):
        OrderFilters(created_at_begin="2026-11-01T00:00:00Z")  # pyright: ignore[reportCallIssue]


def test_a_filter_given_by_position_is_a_type_error():
    with pytest.raises(TypeError, match="positional argument"):
        OrderFilters("2026-11-01T00:00:00Z")  # pyright: ignore[reportCallIssue]


def test_the_filters_are_frozen():
    filters = OrderFilters(side="buy")

    with pytest.raises(dataclasses.FrozenInstanceError):
        filters.side = "sell"  # pyright: ignore[reportAttributeAccessIssue]


def test_the_query_holds_the_given_filters_in_field_order_with_order_type_as_type():
    filters = OrderFilters(state="open", order_type="limit", symbol=" btc-usd ")

    query = filters.query()

    assert list(query.items()) == [("symbol", "BTC-USD"), ("type", "limit"), ("state", "open")]


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        pytest.param(
            {"created_at_end": " ", "symbol": 5},
            ValueError,
            "created_at_end must not be empty or blank",
            id="time-bound-before-symbol",
        ),
        pytest.param(
            {"symbol": " ", "side": 5},
            ValueError,
            "symbol is empty after trimming",
            id="symbol-before-side",
        ),
        pytest.param(
            {"side": "BUY", "order_type": 5},
            ValueError,
            "side must be one of 'buy', 'sell', not 'BUY'",
            id="side-before-order-type",
        ),
        pytest.param(
            {"order_type": 5, "state": "pending"},
            TypeError,
            "order_type must be a str or None, not int",
            id="order-type-before-state",
        ),
    ],
)
def test_the_filters_are_checked_in_field_order(
    given: dict[str, object], error: type[Exception], message: str
):
    filters = OrderFilters(**given)

    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        filters.query()


@pytest.mark.parametrize("name", ["_query", "_CHOSEN_FILTERS", "_TIME_FILTERS"])
def test_the_dispatch_by_name_is_gone(name: str):
    assert not hasattr(order_reads, name)
