"""The checked crypto order spec: typed fields, one kind per order, placed as it is.

``check_order`` returns a ``LimitOrderSpec`` or a ``MarketOrderSpec`` holding every checked
value narrowed to its type, and ``place_order`` takes that one spec, so nothing between the
check and the POST is typed ``object``.
"""

import dataclasses
from decimal import Decimal
from typing import Any, get_args, get_type_hints

import pytest

from greenrobin_stocks._crypto.order_checks import (
    LimitOrderSpec,
    MarketOrderSpec,
    check_order,
)
from greenrobin_stocks._crypto.placement import place_order

pytestmark = pytest.mark.unit


def leaf_types(hint: Any) -> list[Any]:
    """Return ``hint`` and every type nested in its arguments (union members, generics)."""
    return [hint, *(leaf for argument in get_args(hint) for leaf in leaf_types(argument))]


def field_hints(spec_class: type) -> dict[str, Any]:
    """Return each dataclass field's resolved type hint, by field name."""
    hints = get_type_hints(spec_class)
    return {field.name: hints[field.name] for field in dataclasses.fields(spec_class)}


def test_place_order_takes_the_spec_and_no_parameter_typed_object():
    # The return hint is excluded: a Routine's send type is object for every routine.
    hints = get_type_hints(place_order)
    parameters = {name: hint for name, hint in hints.items() if name != "return"}

    assert parameters["spec"] == MarketOrderSpec | LimitOrderSpec
    assert [name for name, hint in parameters.items() if object in leaf_types(hint)] == []


@pytest.mark.parametrize("spec_class", [MarketOrderSpec, LimitOrderSpec])
def test_each_spec_field_is_typed_and_none_is_object(spec_class: type):
    hints = field_hints(spec_class)

    assert [name for name, hint in hints.items() if object in leaf_types(hint)] == []
    assert hints["symbol"] is str
    assert hints["code"] is str
    assert hints["amount"] is Decimal


def test_only_a_limit_spec_has_a_price_and_it_is_never_optional():
    assert field_hints(LimitOrderSpec)["limit_price"] is Decimal
    assert "limit_price" not in field_hints(MarketOrderSpec)


def checked(*, limit_price: object, limit_required: bool) -> object:
    return check_order(
        " doge ",
        "10",
        "buy",
        amount_name="quantity",
        amount_in="quantity",
        limit_price=limit_price,
        limit_required=limit_required,
        time_in_force="gtc",
    )


@pytest.mark.parametrize("limit_required", [True, False])
def test_a_checked_limit_price_makes_a_limit_spec(limit_required: bool):
    spec = checked(limit_price="0.010000", limit_required=limit_required)

    assert spec == LimitOrderSpec(
        symbol=" doge ",
        code="DOGE",
        side="buy",
        amount_in="quantity",
        amount=Decimal(10),
        amount_name="quantity",
        limit_price=Decimal("0.010000"),
    )
    assert type(spec) is LimitOrderSpec


def test_no_limit_price_makes_a_market_spec():
    spec = checked(limit_price=None, limit_required=False)

    assert spec == MarketOrderSpec(
        symbol=" doge ",
        code="DOGE",
        side="buy",
        amount_in="quantity",
        amount=Decimal(10),
        amount_name="quantity",
    )
    assert type(spec) is MarketOrderSpec


@pytest.mark.parametrize("symbol", [7, None, b"DOGE"])
def test_a_symbol_that_is_not_a_str_is_refused_by_type(symbol: object):
    with pytest.raises(TypeError) as raised:
        check_order(
            symbol,
            "10",
            "buy",
            amount_name="quantity",
            amount_in="quantity",
            limit_price=None,
            limit_required=False,
            time_in_force="gtc",
        )

    assert raised.value.args == (f"symbol must be a str, not {type(symbol).__name__}",)
