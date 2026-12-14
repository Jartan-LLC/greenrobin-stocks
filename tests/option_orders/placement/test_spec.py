"""The spec maker ``single_leg_order``: checked values per kind and target, in signature order.

Each refusal is the first failing argument in signature order: a call with two bad
arguments raises the earlier one's refusal.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks._option_orders._placement.checks import (
    CallerPrice,
    ContractTarget,
    IdTarget,
    OrderKind,
    RawContract,
    RawOptionId,
    RawPrice,
    Side,
    SingleLegArgs,
    SingleLegSpec,
    StopLimitPrices,
    single_leg_order,
)
from greenrobin_stocks._options import CheckedContract
from tests.option_orders.placement.support import (
    CALLS,
    OPTION_ID,
    PRICE_NAMES,
    SECOND,
    STRIKE,
    SYMBOL,
    Call,
)

pytestmark = pytest.mark.unit


def shape(name: str) -> tuple[Side, OrderKind, bool]:
    """A method's side, kind and whether it names the option by id, read from its name."""
    side: Side = "buy" if name.startswith("order_buy_") else "sell"
    kind: OrderKind = (
        "stop_limit" if "_stop_limit" in name else "market" if "_market" in name else "limit"
    )
    return side, kind, name.endswith("_by_id")


def make(call: Call, **changes: Any) -> SingleLegSpec:
    """Build the spec a method's call describes, with ``changes`` to its arguments."""
    name, positional, keywords = call
    side, kind, by_id = shape(name)
    first, quantity, position_effect, credit_or_debit, *prices = positional
    arguments: dict[str, Any] = {
        "quantity": quantity,
        "position_effect": position_effect,
        "credit_or_debit": credit_or_debit,
        **dict(zip(PRICE_NAMES[kind], prices, strict=True)),
        **keywords,
        "account_number": None,
        "time_in_force": "gfd" if kind == "market" else "gtc",
    }
    arguments.update(changes)
    target = (
        RawOptionId(arguments.pop("option_id", first))
        if by_id
        else RawContract(
            str(first),
            arguments.pop("expiration_date"),
            arguments.pop("strike"),
            arguments.pop("option_type"),
        )
    )
    limit_name = PRICE_NAMES[kind][0] if kind != "market" else None
    args = SingleLegArgs(
        quantity=arguments.pop("quantity"),
        position_effect=arguments.pop("position_effect"),
        credit_or_debit=arguments.pop("credit_or_debit"),
        limit_price=None if limit_name is None else RawPrice(limit_name, arguments.pop(limit_name)),
        stop_price=(
            RawPrice("stop_price", arguments.pop("stop_price")) if kind == "stop_limit" else None
        ),
        account_number=arguments.pop("account_number"),
        time_in_force=arguments.pop("time_in_force"),
    )
    assert arguments == {}, arguments
    return single_leg_order(side, kind, target, args)


CALL = {call[0]: call for call in CALLS}
# The contract every valid contract call names, as the spec holds it: the symbol upper-cased.
CHECKED = ContractTarget(
    SYMBOL.upper(), CheckedContract(datetime.date(2026, 1, 2), Decimal(STRIKE), "call")
)
LIMIT = CALL["order_buy_option_limit"]
STOP_LIMIT = CALL["order_buy_option_stop_limit"]


# Checked values


@pytest.mark.parametrize("call", CALLS, ids=[call[0] for call in CALLS])
def test_each_methods_valid_call_gives_its_checked_spec(call: Call):
    name, positional, _ = call
    side, kind, by_id = shape(name)

    built = make(call)

    assert (built.side, built.kind) == (side, kind)
    assert str(built.quantity) == str(positional[1])
    assert (built.position_effect, built.direction) == positional[2:4]
    prices = [price for price in (built.prices.limit, built.prices.stop) if price is not None]
    assert [(price.name, str(price.value)) for price in prices] == list(
        zip(PRICE_NAMES[kind], positional[4:], strict=True)
    )
    assert all(type(price.value) is Decimal for price in prices)
    assert built.time_in_force == ("gfd" if kind == "market" else "gtc")
    assert built.account_number is None
    if by_id:
        assert built.target == IdTarget(OPTION_ID)
    else:
        assert built.target == CHECKED


def test_the_prices_and_quantity_keep_the_callers_digits():
    built = make(STOP_LIMIT, quantity="2.0", limit_price="0.400", stop_price=Decimal("0.35"))

    assert str(built.quantity) == "2.0"
    assert built.prices == StopLimitPrices(
        CallerPrice("limit_price", Decimal("0.400")), CallerPrice("stop_price", Decimal("0.35"))
    )
    assert isinstance(built.prices, StopLimitPrices)
    assert str(built.prices.limit.value) == "0.400"


def test_a_given_account_number_and_time_in_force_are_kept():
    built = make(LIMIT, account_number=SECOND, time_in_force="ioc")

    assert (built.account_number, built.time_in_force) == (SECOND, "ioc")


def test_the_option_id_is_held_lower_cased_as_it_is_sent():
    by_id = make(CALL["order_buy_option_limit_by_id"], option_id=OPTION_ID.upper())

    assert by_id.target == IdTarget(OPTION_ID)


def test_a_date_given_as_a_date_is_held_as_its_day():
    built = make(LIMIT, expiration_date=datetime.date(2026, 1, 2))

    assert built.target == CHECKED


def test_the_by_id_twin_takes_no_option_type_and_refuses_nothing_about_one():
    built = make(CALL["order_sell_option_market_by_id"])

    assert built.target == IdTarget(OPTION_ID)


# The first failing argument in signature order raises


@pytest.mark.parametrize(
    ("call", "changes", "error", "starts"),
    [
        pytest.param(
            LIMIT, {"quantity": 0, "time_in_force": "day"}, ValueError, "quantity ", id="quantity"
        ),
        pytest.param(
            LIMIT, {"quantity": 2.0, "position_effect": "x"}, TypeError, "quantity ", id="q-type"
        ),
        pytest.param(
            LIMIT,
            {"position_effect": "both", "price": "0.355"},
            ValueError,
            "position_effect ",
            id="position-effect",
        ),
        pytest.param(
            LIMIT,
            {"credit_or_debit": "credit", "price": "0.355"},
            ValueError,
            "credit_or_debit is 'credit'",
            id="side-rule",
        ),
        pytest.param(
            LIMIT,
            {"credit_or_debit": "both", "price": "0.355"},
            ValueError,
            "credit_or_debit must be one of",
            id="direction",
        ),
        pytest.param(
            STOP_LIMIT,
            {"limit_price": "0", "stop_price": "0.355"},
            ValueError,
            "limit_price ",
            id="limit-before-stop",
        ),
        pytest.param(
            STOP_LIMIT,
            {"stop_price": "0.355", "strike": 122.5},
            ValueError,
            "stop_price ",
            id="stop",
        ),
        pytest.param(
            STOP_LIMIT,
            {"stop_price": "0.355", "expiration_date": "2026-1-2"},
            ValueError,
            "stop_price ",
            id="stop-before-date",
        ),
        pytest.param(
            LIMIT,
            {"expiration_date": "2026-1-2", "strike": 122.5},
            ValueError,
            "expiration_date must be a calendar day written YYYY-MM-DD",
            id="date",
        ),
        pytest.param(
            LIMIT,
            {"strike": 122.5, "option_type": "both"},
            TypeError,
            "strike must be a Decimal, a str or an int",
            id="strike",
        ),
        pytest.param(
            LIMIT,
            {"option_type": "both", "account_number": "AB 12"},
            ValueError,
            "option_type must be one of 'call', 'put', not 'both'",
            id="option-type",
        ),
        pytest.param(
            LIMIT,
            {"account_number": "AB 12", "time_in_force": "day"},
            ValueError,
            "account_number must be a non-empty string of ASCII letters and digits only",
            id="account-number",
        ),
        pytest.param(
            LIMIT,
            {"account_number": 900000002, "time_in_force": "day"},
            TypeError,
            "account_number must be a string",
            id="account-number-type",
        ),
        pytest.param(
            LIMIT, {"time_in_force": "day"}, ValueError, "time_in_force must be one of", id="tif"
        ),
        pytest.param(
            CALL["order_sell_option_market"],
            {"credit_or_debit": "debit", "time_in_force": 1},
            ValueError,
            "credit_or_debit is 'debit'",
            id="market-side-rule",
        ),
        pytest.param(
            CALL["order_buy_option_limit_by_id"],
            {"time_in_force": "day", "option_id": "not-an-id"},
            ValueError,
            "time_in_force must be one of",
            id="tif-before-id",
        ),
        pytest.param(
            CALL["order_buy_option_market_by_id"],
            {"time_in_force": "gtc", "option_id": 7},
            ValueError,
            "time_in_force 'gtc' is refused",
            id="gtc-before-id",
        ),
        pytest.param(
            CALL["order_buy_option_limit_by_id"],
            {"option_id": "not-an-id"},
            ValueError,
            "option_id must be an instrument id",
            id="id",
        ),
        pytest.param(
            CALL["order_buy_option_limit_by_id"],
            {"option_id": 7},
            TypeError,
            "option_id must be a str, not int",
            id="id-type",
        ),
    ],
)
def test_the_first_bad_argument_in_signature_order_is_refused(
    call: Call, changes: dict[str, Any], error: type[Exception], starts: str
):
    with pytest.raises(error) as raised:
        make(call, **changes)

    assert type(raised.value) is error
    assert str(raised.value).startswith(starts)


def test_a_by_id_call_refuses_the_same_values():
    with pytest.raises(ValueError, match=r"^stop_price is 0\.355, but an option price"):
        make(CALL["order_sell_option_stop_limit_by_id"], stop_price="0.355")


# A kind and prices that don't match: internal misuse, refused naming the kind


@pytest.mark.parametrize(
    ("kind", "limit_price", "stop_price", "takes"),
    [
        ("market", RawPrice("price", "0.35"), None, "no price"),
        ("market", None, RawPrice("stop_price", "0.35"), "no price"),
        ("limit", None, None, "a limit price and no stop price"),
        (
            "limit",
            RawPrice("price", "0.35"),
            RawPrice("stop_price", "0.30"),
            "a limit price and no stop price",
        ),
        ("stop_limit", RawPrice("limit_price", "0.40"), None, "a limit price and a stop price"),
        ("stop_limit", None, RawPrice("stop_price", "0.35"), "a limit price and a stop price"),
    ],
)
def test_prices_that_dont_match_the_kind_are_refused(
    kind: OrderKind,
    limit_price: RawPrice | None,
    stop_price: RawPrice | None,
    takes: str,
):
    args = SingleLegArgs(
        quantity=1,
        position_effect="open",
        credit_or_debit="debit",
        limit_price=limit_price,
        stop_price=stop_price,
        account_number=None,
        time_in_force="gtc",
    )

    with pytest.raises(ValueError, match=rf"^a {kind} order takes {takes}$"):
        single_leg_order("buy", kind, RawOptionId(OPTION_ID), args)
