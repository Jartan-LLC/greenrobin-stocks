"""The stock order models, built from the recorded fixtures and synthetic variants of them."""

from collections.abc import Iterable
from typing import Any

import pytest

from greenrobin_stocks import StockOrder, StockOrderExecution, UnreadableFieldError
from greenrobin_stocks._models.base import build, declared_fields
from tests.declared_keys import assert_last_declared_fields
from tests.stock_orders.history.fixtures import first_order

pytestmark = pytest.mark.unit

EMPTY = [
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(..., id="absent"),
]

# Each key the order declares from the live reads: the value sent, and the value read.
ORDER_KEYS: dict[str, tuple[object, object]] = {
    "account_number_rhs": ("910000001", "910000001"),
    "has_ipo_access_custom_price_limit": (False, False),
    "ipo_access_cancellation_reason": ("synthetic-reason", "synthetic-reason"),
    "is_editable": (False, False),
    "is_ipo_access_order": (False, False),
    "is_ipo_access_price_finalized": (True, True),
    "is_primary_account": (True, True),
    "is_visible_to_user": (True, True),
    "last_update_version": (3, 3),
    "order_form_type": ("synthetic-form", "synthetic-form"),
    "order_form_version": (2, 2),
    "override_day_trade_checks": (False, False),
    "override_dtbp_checks": (False, False),
    "placed_agent": ("synthetic-agent", "synthetic-agent"),
    "response_category": ("synthetic-category", "synthetic-category"),
    "tax_lot_selection_type": ("synthetic-selection", "synthetic-selection"),
    "user_cancel_request_state": ("synthetic-state", "synthetic-state"),
    "user_uuid": (
        "3c2b1a09-8f7e-4d6c-9b5a-4f3e2d1c0b9a",
        "3c2b1a09-8f7e-4d6c-9b5a-4f3e2d1c0b9a",
    ),
}
# The keys the live reads saw only null or empty, named in the class docstrings.
ORDER_NULL_OR_EMPTY: dict[str, object] = {
    "agent_display_name": None,
    "agent_id": None,
    "approval_id": None,
    "canceled_agent_id": None,
    "canceled_agent_name": None,
    "ftt_fees": None,
    "ftt_fx_fees": None,
    "investment_schedule_id": None,
    "ipo_access_lower_collared_price": None,
    "ipo_access_lower_price": None,
    "ipo_access_requested_quantity": None,
    "ipo_access_upper_collared_price": None,
    "ipo_access_upper_price": None,
    "last_trail_price_source": "",
    "parent_advanced_order_contingency_type": None,
    "parent_advanced_order_id": None,
    "pending_cancel_open_agent": None,
    "reject_reason": None,
    "replaces": None,
    "requested_notional_amount": None,
    "root_advanced_order_contingency_type": None,
    "root_advanced_order_id": None,
    "sales_taxes": [],
    "stop_triggered_at": None,
}
EXECUTION_NULL_OR_EMPTY: dict[str, object] = {
    "ftt_fee": None,
    "ftt_fx_fee": None,
    "ipo_access_execution_rank": None,
    "sales_taxes": [],
}


def emptied(record: dict[str, Any], names: Iterable[str], empty: object) -> dict[str, Any]:
    for name in names:
        record.pop(name, None)
        if empty is not ...:
            record[name] = empty
    return record


def test_an_order_reads_each_key_seen_set_live_with_its_kind():
    payload = first_order()
    payload.update({name: value for name, (value, _) in ORDER_KEYS.items()})

    order = build(StockOrder, payload)

    for name, (_, expected) in ORDER_KEYS.items():
        value = getattr(order, name)
        assert (value, type(value)) == (expected, type(expected)), name


@pytest.mark.parametrize("empty", EMPTY)
def test_an_orders_key_seen_set_live_reads_none_when_absent_null_or_empty(empty: object):
    order = build(StockOrder, emptied(first_order(), ORDER_KEYS, empty))

    for name in ORDER_KEYS:
        assert getattr(order, name) is None, name


def test_the_keys_seen_set_live_are_the_orders_last_declared_fields():
    assert_last_declared_fields(StockOrder, ORDER_KEYS)


def test_a_version_that_isnt_a_whole_number_raises_naming_the_field():
    payload = first_order()
    payload["order_form_version"] = "2.5"

    with pytest.raises(UnreadableFieldError) as raised:
        build(StockOrder, payload)

    assert str(raised.value) == "StockOrder.order_form_version: expected a whole number"


def test_an_orders_and_executions_null_or_empty_keys_stay_in_raw():
    payload = first_order()
    payload.update(ORDER_NULL_OR_EMPTY)
    payload["executions"][0].update(EXECUTION_NULL_OR_EMPTY)

    order = build(StockOrder, payload)

    assert order.executions is not None
    for model, read, keys in (
        (StockOrder, order, ORDER_NULL_OR_EMPTY),
        (StockOrderExecution, order.executions[0], EXECUTION_NULL_OR_EMPTY),
    ):
        for name, value in keys.items():
            assert name not in declared_fields(model), name
            assert not hasattr(read, name), name
            assert read.raw[name] == value, name
            assert f"``{name}``" in (model.__doc__ or ""), name


@pytest.mark.parametrize(
    ("name", "value"),
    [
        pytest.param("last_trail_price_updated_at", "2026-01-02T03:04:05Z", id="set-once"),
        pytest.param("last_trail_price", {"synthetic_key": "synthetic value"}, id="object"),
    ],
)
def test_a_held_set_key_stays_in_raw(name: str, value: object):
    payload = first_order()
    payload[name] = value

    order = build(StockOrder, payload)

    assert name not in declared_fields(StockOrder)
    assert not hasattr(order, name)
    assert order.raw[name] == value
