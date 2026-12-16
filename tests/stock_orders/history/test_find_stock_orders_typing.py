# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking reads ``find_stock_orders``' keywords from ``StockOrderFilters``.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped refusing the unknown keyword or the
wrong value type below, it would fail on that ignore. Each call also runs, so the refusal
pyright reports is the one the method raises, before anything is sent.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, StockOrder
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import (
    INSTRUMENTS_URL,
    answer_listing,
    googl_page,
    register_list,
)

pytestmark = pytest.mark.unit


def test_a_keyword_of_every_kind_is_accepted(client: Client, http: HttpMock):
    http.get(INSTRUMENTS_URL, query={"symbol": "GOOGL"}, json=googl_page())
    answer_listing(http)
    register_list(http)

    found: list[StockOrder] = client.find_stock_orders(
        symbol="GOOGL",
        state="filled",
        extended_hours=None,
        quantity=Decimal(1),
        price="1",
        fees=0,
        executions=None,
        executed_notional=None,
        created_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        order_form_version=None,
    )

    assert found == []


def test_an_unknown_keyword_is_refused(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="'stat'"):
        client.find_stock_orders(stat="filled")  # pyright: ignore[reportCallIssue]

    assert http.calls == []


def test_a_list_value_for_a_list_field_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^executions must be None"):
        client.find_stock_orders(executions=[1])  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_float_number_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^quantity "):
        client.find_stock_orders(quantity=1.0)  # pyright: ignore[reportArgumentType]

    assert http.calls == []
