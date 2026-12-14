"""The option-order vocabulary and argument checks, each pure and run directly."""

import dataclasses
import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks._option_orders._placement.checks import (
    DIRECTIONS,
    OPTION_TYPES,
    POSITION_EFFECTS,
    SIDES,
    TIMES_IN_FORCE,
    CallerPrice,
    ContractTarget,
    IdTarget,
    LimitPrices,
    OrderKind,
    Side,
    SingleLegSpec,
    check_direction_for_side,
    check_price,
    check_whole_quantity,
)
from greenrobin_stocks._options import CheckedContract
from greenrobin_stocks._orders.choices import check_choice
from tests.option_orders.placement.support import OPTION_ID, exactly

pytestmark = pytest.mark.unit


# Vocabulary


def test_the_choice_tuples_hold_the_contracts_values_in_order():
    assert POSITION_EFFECTS == ("open", "close")
    assert DIRECTIONS == ("credit", "debit")
    assert SIDES == ("buy", "sell")
    assert OPTION_TYPES == ("call", "put")
    assert TIMES_IN_FORCE == ("gtc", "gfd", "ioc", "opg")


def test_the_aliases_name_the_sides_and_the_kinds():
    assert Side.__args__ == ("buy", "sell")
    assert OrderKind.__args__ == ("limit", "stop_limit", "market")


def spec(**changes: Any) -> SingleLegSpec:
    values: dict[str, Any] = {
        "side": "buy",
        "target": IdTarget(OPTION_ID),
        "quantity": Decimal(2),
        "position_effect": "open",
        "direction": "debit",
        "prices": LimitPrices(CallerPrice("price", Decimal("0.35"))),
        "time_in_force": "gtc",
        "account_number": None,
    }
    values.update(changes)
    return SingleLegSpec(**values)


@pytest.mark.parametrize(
    ("instance", "field"),
    [
        (
            ContractTarget(
                "AAPL", CheckedContract(datetime.date(2026, 1, 2), Decimal("122.5555"), "call")
            ),
            "contract",
        ),
        (IdTarget(OPTION_ID), "option_id"),
        (spec(), "quantity"),
    ],
    ids=["ContractTarget", "IdTarget", "SingleLegSpec"],
)
def test_targets_and_spec_are_frozen(instance: object, field: str):
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(instance, field, None)


# A symbol and a contract no check would pass, of the types the target holds.
UNCHECKED_TARGET = ContractTarget(
    "", CheckedContract(datetime.date(2026, 1, 2), Decimal(-5), "both")
)


def test_building_a_spec_or_target_directly_runs_no_check():
    unchecked = spec(
        side="buy",
        direction="credit",
        quantity=Decimal(-1),
        position_effect="both",
        prices=LimitPrices(CallerPrice("price", Decimal("0.355"))),
        time_in_force="day",
        target=UNCHECKED_TARGET,
    )

    assert unchecked.quantity == Decimal(-1)
    assert unchecked.target == UNCHECKED_TARGET
    assert [field.name for field in dataclasses.fields(SingleLegSpec)] == [
        "side",
        "target",
        "quantity",
        "position_effect",
        "direction",
        "prices",
        "time_in_force",
        "account_number",
    ]


# Quantity: a positive whole number of contracts


@pytest.mark.parametrize(
    ("value", "expected"),
    [(2, "2"), ("2", "2"), (Decimal(2), "2"), ("2.0", "2.0"), ("1E+1", "1E+1")],
)
def test_a_whole_quantity_is_returned_with_its_digits(value: object, expected: str):
    checked = check_whole_quantity(value, "quantity", "contracts")

    assert type(checked) is Decimal
    assert str(checked) == expected


@pytest.mark.parametrize(
    ("value", "shown"),
    [(0, "0"), (-1, "-1"), (Decimal("1.5"), "1.5"), ("0.5", "0.5"), ("-0.0", "-0.0")],
)
def test_a_zero_negative_or_fractional_quantity_is_refused(value: object, shown: str):
    with pytest.raises(
        ValueError,
        match=exactly(f"quantity must be a positive whole number of contracts, not {shown}"),
    ) as raised:
        check_whole_quantity(value, "quantity", "contracts")

    assert type(raised.value) is ValueError


def test_the_quantity_label_is_shown_verbatim():
    with pytest.raises(ValueError, match=r"^spread\[0\]\.ratio_quantity must be a positive "):
        check_whole_quantity("1.5", "spread[0].ratio_quantity", "contracts")


@pytest.mark.parametrize("value", [True, 2.0, None, [2]])
def test_a_quantity_of_a_refused_type_raises_the_numeric_rules_type_error(value: object):
    with pytest.raises(TypeError, match=r"^quantity must be a Decimal, a str or an int, not ") as e:
        check_whole_quantity(value, "quantity", "contracts")

    assert type(e.value) is TypeError


@pytest.mark.parametrize("value", ["abc", "NaN", "Infinity", ""])
def test_a_quantity_that_isnt_a_finite_number_raises_the_numeric_rules_value_error(value: str):
    with pytest.raises(ValueError, match=r"^quantity ") as raised:
        check_whole_quantity(value, "quantity", "contracts")

    assert "whole number of contracts" not in str(raised.value)


# Prices: positive, whole cents


@pytest.mark.parametrize(
    ("value", "expected"), [("0.35", "0.35"), ("0.350", "0.350"), ("1.60", "1.60"), (1, "1")]
)
def test_a_positive_price_in_whole_cents_is_returned_with_its_digits(value: object, expected: str):
    assert str(check_price(value, "price")) == expected


@pytest.mark.parametrize(("value", "shown"), [(0, "0"), ("-0.35", "-0.35"), ("0.00", "0.00")])
def test_a_zero_or_negative_price_is_refused(value: object, shown: str):
    with pytest.raises(
        ValueError, match=exactly(f"limit_price must be a positive price, not {shown}")
    ) as raised:
        check_price(value, "limit_price")

    assert type(raised.value) is ValueError


@pytest.mark.parametrize("value", ["0.355", "0.37733", "1.001"])
def test_a_price_finer_than_a_cent_is_refused(value: str):
    with pytest.raises(
        ValueError,
        match=exactly(
            f"stop_price is {value}, but an option price is a whole number of cents ($0.01)"
        ),
    ) as raised:
        check_price(value, "stop_price")

    assert type(raised.value) is ValueError


def test_a_float_price_raises_the_numeric_rules_type_error():
    with pytest.raises(TypeError, match=r"^price must be a Decimal, a str or an int, not float"):
        check_price(0.35, "price")


# Choices: exact members


@pytest.mark.parametrize(
    "accepted", [POSITION_EFFECTS, DIRECTIONS, SIDES, OPTION_TYPES, TIMES_IN_FORCE]
)
def test_each_member_is_accepted_and_returned(accepted: tuple[str, ...]):
    for member in accepted:
        assert check_choice(member, "name", accepted) is member


@pytest.mark.parametrize(
    ("value", "name", "accepted", "listed"),
    [
        ("OPEN", "position_effect", POSITION_EFFECTS, "'open', 'close'"),
        (" open", "position_effect", POSITION_EFFECTS, "'open', 'close'"),
        ("both", "option_type", OPTION_TYPES, "'call', 'put'"),
        ("day", "time_in_force", TIMES_IN_FORCE, "'gtc', 'gfd', 'ioc', 'opg'"),
        ("", "credit_or_debit", DIRECTIONS, "'credit', 'debit'"),
    ],
)
def test_a_value_outside_the_choices_is_refused_listing_them(
    value: str, name: str, accepted: tuple[str, ...], listed: str
):
    with pytest.raises(
        ValueError, match=exactly(f"{name} must be one of {listed}, not {value!r}")
    ) as raised:
        check_choice(value, name, accepted)

    assert type(raised.value) is ValueError


@pytest.mark.parametrize(("value", "kind"), [(None, "NoneType"), (1, "int"), (b"open", "bytes")])
def test_a_choice_that_isnt_a_str_raises_type_error(value: object, kind: str):
    with pytest.raises(TypeError) as raised:
        check_choice(value, "position_effect", POSITION_EFFECTS)

    assert type(raised.value) is TypeError
    assert str(raised.value) == f"position_effect must be a str, not {kind}"


# Direction against side


@pytest.mark.parametrize(("direction", "side"), [("credit", "buy"), ("debit", "sell")])
def test_a_buy_marked_credit_or_a_sell_marked_debit_is_refused(direction: str, side: Side):
    with pytest.raises(
        ValueError,
        match=exactly(
            f"credit_or_debit is {direction!r}, but a buy pays a premium ('debit') "
            "and a sell receives one ('credit')"
        ),
    ) as raised:
        check_direction_for_side(direction, side, "credit_or_debit")

    assert type(raised.value) is ValueError


@pytest.mark.parametrize(("direction", "side"), [("debit", "buy"), ("credit", "sell")])
def test_a_buy_paying_or_a_sell_receiving_passes(direction: str, side: Side):
    assert check_direction_for_side(direction, side, "credit_or_debit") is None
