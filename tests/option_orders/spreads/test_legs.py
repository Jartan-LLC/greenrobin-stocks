"""A spread's argument checks: pure, so no client is needed.

``spread_order`` is called as a method calls it; each refusal is asserted with its exact
built-in class and the required parts of its message.
"""

import dataclasses
import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks._option_orders._placement import ContractTarget, IdTarget
from greenrobin_stocks._option_orders._spreads.legs import (
    SpreadLeg,
    SpreadSpec,
    spread_order,
)
from greenrobin_stocks._options import CheckedContract
from tests.option_orders.spreads.support import (
    EXPIRATION,
    OPTION_ID,
    SECOND_ID,
    SECOND_STRIKE,
    STRIKE,
    contract_leg,
    contract_legs,
    exactly,
    id_leg,
)

pytestmark = pytest.mark.unit

KEYS_LISTED = (
    "'expiration_date', 'strike', 'option_type', 'option_id', 'effect', 'action', 'ratio_quantity'"
)


def order(**arguments: object) -> SpreadSpec:
    """``spread_order`` with the base spread's valid arguments, ``arguments`` replacing them."""
    values: dict[str, Any] = {
        "symbol": " aapl ",
        "quantity": 2,
        "direction": "debit",
        "price": "0.35",
        "spread": contract_legs(),
        "account_number": None,
        "time_in_force": "gtc",
        **arguments,
    }
    return spread_order(**values)


def refused(error: type[Exception], **arguments: object) -> str:
    """The message of the refusal ``arguments`` cause, checking its class is exactly ``error``."""
    with pytest.raises(error) as raised:
        order(**arguments)
    assert type(raised.value) is error
    return str(raised.value)


def with_leg(leg: object, position: int = 1) -> list[object]:
    """The base spread's legs with ``leg`` at ``position``."""
    legs: list[object] = list(contract_legs())
    legs[position] = leg
    return legs


# The checked spread


def test_the_spec_holds_the_checked_values_of_contract_legs():
    spec = order(
        quantity="2.0",
        spread=[
            contract_leg(ratio_quantity="2.0"),
            contract_leg(SECOND_STRIKE, action="sell", effect="close"),
        ],
    )

    assert (spec.symbol, str(spec.quantity), spec.direction, str(spec.price)) == (
        "AAPL",
        "2.0",
        "debit",
        "0.35",
    )
    assert (spec.time_in_force, spec.account_number) == ("gtc", None)
    assert spec.legs == (
        SpreadLeg(0, contract_target(STRIKE), "open", "buy", 2),
        SpreadLeg(1, contract_target(SECOND_STRIKE), "close", "sell", 1),
    )
    assert type(spec.legs[0].ratio_quantity) is int
    assert str(spec.legs[0].target.contract.strike_price) == STRIKE  # type: ignore[union-attr]


def contract_target(strike: str) -> ContractTarget:
    """The checked target of the base spread's AAPL call of ``strike``."""
    day = datetime.date.fromisoformat(EXPIRATION)
    return ContractTarget("AAPL", CheckedContract(day, Decimal(strike), "call"))


def test_the_spec_holds_id_legs_and_mixed_legs_with_each_id_checked_and_lower_cased():
    spec = order(
        spread=[contract_leg(), id_leg(SECOND_ID.upper(), action="sell")],
        account_number="900000002",
    )

    assert spec.legs[1] == SpreadLeg(1, IdTarget(SECOND_ID), "open", "sell", 1)
    assert spec.account_number == "900000002"
    assert order(spread=[id_leg(), id_leg(SECOND_ID)]).legs[0].target == IdTarget(OPTION_ID)


def test_a_generator_of_legs_is_read_once():
    spec = order(spread=(leg for leg in contract_legs()))

    assert len(spec.legs) == 2


def test_leg_and_spec_are_frozen_and_built_directly_with_no_check():
    leg = SpreadLeg(-1, IdTarget("not an id"), "sideways", "buy", 0)
    spec = SpreadSpec("", Decimal(-1), "both", Decimal("0.001"), (leg,), "day", "AB 12")  # pyright: ignore[reportArgumentType]

    with pytest.raises(dataclasses.FrozenInstanceError):
        leg.index = 0  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.symbol = "AAPL"  # type: ignore[misc]


# spread as a whole


@pytest.mark.parametrize("spread", ["legs", b"x", bytearray(), {"strike": "1"}, 5])
def test_spread_of_the_wrong_type_is_refused_naming_spread(spread: object):
    message = refused(TypeError, spread=spread)

    assert message.startswith("spread must be an iterable of legs")
    assert type(spread).__name__ in message


@pytest.mark.parametrize("count", [0, 1])
def test_fewer_than_two_legs_is_refused(count: int):
    message = refused(ValueError, spread=contract_legs()[:count])

    assert message == f"spread must have at least two legs, not {count}"


# Each leg's shape


@pytest.mark.parametrize("position", [0, 1])
def test_a_leg_that_is_not_a_mapping_is_refused_naming_it(position: int):
    message = refused(TypeError, spread=with_leg(["strike", STRIKE], position))

    assert message == f"spread[{position}] must be a mapping of leg keys, not list"


@pytest.mark.parametrize(
    ("old", "new"), [("expirationDate", "expiration_date"), ("optionType", "option_type")]
)
@pytest.mark.parametrize("position", [0, 1])
def test_a_renamed_key_is_refused_naming_its_new_name(old: str, new: str, position: int):
    leg = contract_leg()
    leg[old] = leg.pop(new)

    message = refused(ValueError, spread=with_leg(leg, position))

    assert message == f"spread[{position}] has the key {old!r}, renamed {new!r} in 4.0.0"


@pytest.mark.parametrize("key", ["ratio_qty", "note"])
@pytest.mark.parametrize("position", [0, 1])
def test_an_unknown_key_is_refused_listing_the_seven(key: str, position: int):
    message = refused(ValueError, spread=with_leg(contract_leg(**{key: 1}), position))

    assert message == f"spread[{position}] has an unknown key {key!r}; a leg takes {KEYS_LISTED}"


@pytest.mark.parametrize("key", ["expiration_date", "strike", "option_type"])
@pytest.mark.parametrize("position", [0, 1])
def test_a_leg_giving_both_forms_is_refused(key: str, position: int):
    leg = id_leg(**{key: contract_leg()[key]})

    message = refused(ValueError, spread=with_leg(leg, position))

    assert message == (
        f"spread[{position}] gives option_id and {key}; a leg gives either option_id or its "
        "contract (expiration_date, strike, option_type), not both"
    )


@pytest.mark.parametrize("position", [0, 1])
def test_a_leg_giving_neither_form_is_refused(position: int):
    leg = {"effect": "open", "action": "buy", "ratio_quantity": 1}

    message = refused(ValueError, spread=with_leg(leg, position))

    assert message == (
        f"spread[{position}] must give option_id or its contract "
        "(expiration_date, strike, option_type)"
    )


@pytest.mark.parametrize(
    ("by_id", "key"),
    [
        *[
            (False, key)
            for key in (
                "expiration_date",
                "strike",
                "option_type",
                "effect",
                "action",
                "ratio_quantity",
            )
        ],
        *[(True, key) for key in ("effect", "action", "ratio_quantity")],
    ],
)
@pytest.mark.parametrize("position", [0, 1])
def test_a_missing_key_is_refused_naming_it(by_id: bool, key: str, position: int):
    leg = id_leg() if by_id else contract_leg()
    del leg[key]

    message = refused(ValueError, spread=with_leg(leg, position))

    assert message == f"spread[{position}] is missing the key {key!r}"


# Each leg's values


@pytest.mark.parametrize(
    ("keys", "error", "parts"),
    [
        ({"strike": 122.5}, TypeError, ["spread[1].strike", "float"]),
        ({"strike": True}, TypeError, ["spread[1].strike", "bool"]),
        ({"strike": "abc"}, ValueError, ["spread[1].strike", "abc"]),
        ({"option_type": "both"}, ValueError, ["spread[1].option_type", "'both'", "'call'"]),
        ({"option_type": "CALL"}, ValueError, ["spread[1].option_type", "'CALL'", "'put'"]),
        ({"option_type": 1}, TypeError, ["spread[1].option_type", "int"]),
        ({"effect": "opened"}, ValueError, ["spread[1].effect", "'opened'", "'open', 'close'"]),
        ({"effect": None}, TypeError, ["spread[1].effect", "NoneType"]),
        ({"action": "short"}, ValueError, ["spread[1].action", "'short'", "'buy', 'sell'"]),
        ({"ratio_quantity": 0}, ValueError, ["spread[1].ratio_quantity", "positive whole", " 0"]),
        ({"ratio_quantity": -1}, ValueError, ["spread[1].ratio_quantity", "-1"]),
        ({"ratio_quantity": Decimal("1.5")}, ValueError, ["spread[1].ratio_quantity", "1.5"]),
        ({"ratio_quantity": 1.0}, TypeError, ["spread[1].ratio_quantity", "float"]),
    ],
)
def test_a_leg_value_its_rule_refuses_is_refused_with_its_label(
    keys: dict[str, object], error: type[Exception], parts: list[str]
):
    message = refused(error, spread=with_leg({**contract_leg(SECOND_STRIKE), **keys}))

    for part in parts:
        assert part in message


def test_the_first_leg_value_refused_is_named_in_key_order():
    message = refused(ValueError, spread=with_leg(contract_leg(option_type="both", effect="x")))

    assert message.startswith("spread[1].option_type")


# The same option twice, before any request


@pytest.mark.parametrize(
    ("legs", "pair"),
    [
        ([contract_leg("122.5"), contract_leg("122.50", action="sell")], (0, 1)),
        (
            [
                contract_leg(),
                contract_leg(SECOND_STRIKE),
                contract_leg("127.50", action="sell"),
            ],
            (1, 2),
        ),
        ([id_leg(), id_leg(action="sell")], (0, 1)),
        ([id_leg(), id_leg(OPTION_ID.upper(), action="sell")], (0, 1)),
    ],
    ids=["equal-strikes", "first-pair-of-three", "equal-ids", "ids-differ-in-case"],
)
def test_two_legs_naming_one_option_are_refused_naming_the_first_pair(
    legs: list[object], pair: tuple[int, int]
):
    message = refused(ValueError, spread=legs)

    assert message == (
        f"spread[{pair[0]}] and spread[{pair[1]}] name the same option; "
        "a spread names each option once"
    )


@pytest.mark.parametrize(
    "other",
    [
        contract_leg(option_type="put"),
        contract_leg(expiration_date="2026-01-09"),
        contract_leg(SECOND_STRIKE),
    ],
    ids=["type", "date", "strike"],
)
def test_legs_differing_in_type_date_or_strike_are_accepted(other: dict[str, object]):
    assert len(order(spread=[contract_leg(), other]).legs) == 2


def test_a_non_str_id_gets_no_repeat_key_and_is_left_to_the_id_check():
    message = refused(TypeError, spread=[id_leg(7), id_leg(7)])

    assert message == "spread[0].option_id must be a str, not int"


# Check order: the first failure wins


@pytest.mark.parametrize(
    ("arguments", "error", "start"),
    [
        ({"symbol": None, "quantity": 0}, TypeError, "symbol"),
        ({"symbol": "  ", "quantity": 0}, ValueError, "symbol"),
        ({"quantity": 0, "spread": with_leg({"optionType": "call"})}, ValueError, "quantity"),
        ({"direction": "both", "price": 0}, ValueError, "direction"),
        ({"price": 0, "spread": []}, ValueError, "price"),
        (
            {"spread": with_leg(contract_leg(effect="x", optionType="call")), "price": "0.35"},
            ValueError,
            "spread[1] has the key 'optionType'",
        ),
        (
            {"spread": with_leg(contract_leg(effect="x")), "account_number": "AB 12"},
            ValueError,
            "spread[1].effect",
        ),
        (
            {"spread": [id_leg(), id_leg()], "time_in_force": "day"},
            ValueError,
            "spread[0] and spread[1]",
        ),
        ({"account_number": "AB 12", "time_in_force": "day"}, ValueError, "account_number"),
        (
            {"spread": [id_leg("not-an-id"), id_leg(SECOND_ID)], "time_in_force": "day"},
            ValueError,
            "time_in_force",
        ),
        (
            {"spread": [id_leg(SECOND_ID), id_leg("not-an-id"), id_leg(7)]},
            ValueError,
            "spread[1].option_id must be an instrument id",
        ),
    ],
    ids=[
        "symbol-type-before-quantity",
        "blank-symbol-before-quantity",
        "quantity-before-legs",
        "direction-before-price",
        "price-before-spread",
        "key-before-value",
        "leg-before-account-number",
        "repeat-before-time-in-force",
        "account-number-before-time-in-force",
        "time-in-force-before-ids",
        "ids-in-leg-order",
    ],
)
def test_the_checks_run_in_signature_order(
    arguments: dict[str, object], error: type[Exception], start: str
):
    message = refused(error, **arguments)

    assert message.startswith(start), message


def test_a_bad_time_in_force_alone_is_refused():
    message = refused(ValueError, time_in_force="day")

    assert message.startswith("time_in_force must be one of 'gtc', 'gfd', 'ioc', 'opg'")


# The quantity counts spreads; a leg's ratio counts contracts


def test_a_fractional_spread_quantity_is_refused_as_a_number_of_spreads():
    with pytest.raises(
        ValueError, match=exactly("quantity must be a positive whole number of spreads, not 1.5")
    ):
        order(quantity="1.5")


def test_a_fractional_ratio_quantity_is_refused_as_a_number_of_contracts():
    with pytest.raises(
        ValueError,
        match=exactly(
            "spread[1].ratio_quantity must be a positive whole number of contracts, not 1.5"
        ),
    ):
        order(spread=with_leg(contract_leg(ratio_quantity="1.5")))


# The net price


@pytest.mark.parametrize(
    ("price", "error", "text"),
    [
        (
            "0.355",
            ValueError,
            "price is 0.355, but an option price is a whole number of cents ($0.01)",
        ),
        (
            "0.37733",
            ValueError,
            "price is 0.37733, but an option price is a whole number of cents ($0.01)",
        ),
        (0, ValueError, "price must be greater than zero, not 0"),
        (-1, ValueError, "price must be greater than zero, not -1"),
    ],
)
def test_a_net_price_not_positive_or_off_whole_cents_is_refused(
    price: object, error: type[Exception], text: str
):
    with pytest.raises(error, match=exactly(text)):
        order(price=price)


def test_a_float_net_price_is_refused_by_the_numeric_rule():
    message = refused(TypeError, price=0.35)

    assert "price" in message


@pytest.mark.parametrize("price", ["0.37", "0.370"])
def test_a_whole_cents_net_price_takes_no_tick_in_the_argument_checks(price: str):
    assert str(order(price=price).price) == price
