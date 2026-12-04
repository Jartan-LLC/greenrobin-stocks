"""The option order models, built from the copied fixtures and synthetic variants of them."""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import OptionOrder, OptionOrderExecution, OptionOrderLeg
from greenrobin_stocks._models.base import Model, build, declared_fields
from tests.declared_keys import assert_kept_in_raw, assert_last_declared_fields
from tests.option_orders.history.fixtures import first_order

pytestmark = pytest.mark.unit

EMPTY = [
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(..., id="absent"),
]

# Each key the order declares from the live reads: the value sent, and the value read.
ORDER_KEYS: dict[str, tuple[object, object]] = {
    "account_number_rhs": ("910000001", "910000001"),
    "average_net_premium_paid": ("-12.5000", Decimal("-12.5000")),
    "client_ask_at_submission": ("0.13", Decimal("0.13")),
    "client_bid_at_submission": ("0.11", Decimal("0.11")),
    "contract_fees": ("0", Decimal(0)),
    "derived_state": ("synthetic-state", "synthetic-state"),
    "estimated_total_net_amount": ("12.53", Decimal("12.53")),
    "estimated_total_net_amount_direction": ("debit", "debit"),
    "form_source": ("synthetic-form", "synthetic-form"),
    "gold_savings": ("0", Decimal(0)),
    "is_replaceable": (False, False),
    "market_hours": ("regular_hours", "regular_hours"),
    "placed_agent": ("synthetic-agent", "synthetic-agent"),
    "pro_trader_fees": ("0", Decimal(0)),
    "strategy": ("synthetic_strategy", "synthetic_strategy"),
    "trade_value_multiplier": ("100.0000", Decimal("100.0000")),
}
LEG_KEYS: dict[str, tuple[object, object]] = {
    "long_strategy_code": ("synthetic_long_code", "synthetic_long_code"),
    "short_strategy_code": ("synthetic_short_code", "synthetic_short_code"),
}
# The keys the live reads saw only null or empty, named in the class docstring.
ORDER_NULL_OR_EMPTY = (
    "agent_display_name",
    "agent_id",
    "approval_id",
    "canceled_agent_id",
    "canceled_agent_name",
    "client_time_at_submission",
    "response_category",
    "sales_taxes",
)


def emptied(record: dict[str, Any], names: Iterable[str], empty: object) -> dict[str, Any]:
    for name in names:
        record.pop(name, None)
        if empty is not ...:
            record[name] = empty
    return record


def test_an_order_and_its_leg_read_each_key_seen_set_live_with_its_kind():
    payload = first_order()
    payload.update({name: value for name, (value, _) in ORDER_KEYS.items()})
    payload["legs"][0].update({name: value for name, (value, _) in LEG_KEYS.items()})

    order = build(OptionOrder, payload)

    for name, (_, expected) in ORDER_KEYS.items():
        value = getattr(order, name)
        assert (value, type(value)) == (expected, type(expected)), name
    assert order.legs is not None
    for name, (_, expected) in LEG_KEYS.items():
        value = getattr(order.legs[0], name)
        assert (value, type(value)) == (expected, type(expected)), name


@pytest.mark.parametrize("empty", EMPTY)
def test_an_orders_and_legs_key_seen_set_live_reads_none_when_absent_null_or_empty(
    empty: object,
):
    payload = emptied(first_order(), ORDER_KEYS, empty)
    emptied(payload["legs"][0], LEG_KEYS, empty)

    order = build(OptionOrder, payload)

    for name in ORDER_KEYS:
        assert getattr(order, name) is None, name
    assert order.legs is not None
    for name in LEG_KEYS:
        assert getattr(order.legs[0], name) is None, name


@pytest.mark.parametrize(
    ("model", "keys"),
    [(OptionOrder, ORDER_KEYS), (OptionOrderLeg, LEG_KEYS)],
    ids=["OptionOrder", "OptionOrderLeg"],
)
def test_the_keys_seen_set_live_are_the_models_last_declared_fields(
    model: type[Model], keys: dict[str, tuple[object, object]]
):
    assert_last_declared_fields(model, keys)


def test_an_orders_null_or_empty_keys_stay_in_raw():
    payload = first_order()

    order = build(OptionOrder, payload)

    for name in ORDER_NULL_OR_EMPTY:
        assert name not in declared_fields(OptionOrder), name
        assert not hasattr(order, name), name
        assert order.raw[name] == payload[name], name
        assert f"``{name}``" in (OptionOrder.__doc__ or ""), name


def test_the_leg_declares_the_option_instruments_strategy_code_names():
    assert {"long_strategy_code", "short_strategy_code"} <= set(declared_fields(OptionOrderLeg))


def test_an_executions_trade_date_stays_in_raw_named_in_the_docstring():
    sent = {"trade_date": None}

    assert_kept_in_raw(OptionOrderExecution, build(OptionOrderExecution, sent), sent)
