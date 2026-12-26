"""Refusals through the methods on both clients.

Each stage-1 refusal class is shown on ``order_option_spread`` and on a wrapper, sending no
request; a lookup's input refusal of any leg in any position sends nothing; the checks that
need the found options run after the lookups' reads, with no account read and no POST.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, InactiveOptionError, OptionOrder
from tests.conftest import HttpMock, posts
from tests.option_orders.spreads.support import (
    FOREIGN_ID,
    INSTRUMENT_READ,
    METHOD_NAMES,
    OPTION_ID,
    SECOND_ID,
    SECOND_STRIKE,
    STRIKE,
    account_reads,
    answer_by_id,
    answer_contract_lookups,
    answer_listing,
    answer_post,
    by_id_read,
    contract_leg,
    contract_legs,
    id_leg,
    requests,
    search,
    second_record,
)

pytestmark = pytest.mark.unit


def place(client: Client, name: str, **overrides: Any) -> object:
    """Call ``name`` with the base spread's valid arguments, ``overrides`` replacing them."""
    values: dict[str, Any] = {
        "symbol": "aapl",
        "quantity": 2,
        "direction": "debit",
        "price": "0.35",
        "spread": contract_legs(),
        **overrides,
    }
    leading = [values.pop("symbol"), values.pop("quantity")]
    direction = values.pop("direction")
    if name == "order_option_spread":
        leading.append(direction)
    leading.append(values.pop("price"))
    return getattr(client, name)(*leading, **values)


def legs_with(leg: object, position: int = 1) -> list[object]:
    legs: list[object] = list(contract_legs())
    legs[position] = leg
    return legs


def renamed() -> dict[str, object]:
    leg = contract_leg(SECOND_STRIKE)
    leg["optionType"] = leg.pop("option_type")
    return leg


def missing_effect() -> dict[str, object]:
    leg = contract_leg(SECOND_STRIKE)
    del leg["effect"]
    return leg


# One case per refusal class: (id, overrides, exception class, message part).
STAGE_ONE = [
    ("symbol-type", {"symbol": None}, TypeError, "symbol"),
    ("symbol-blank", {"symbol": "  "}, ValueError, "symbol"),
    ("quantity", {"quantity": 0}, ValueError, "quantity"),
    ("quantity-type", {"quantity": 1.0}, TypeError, "quantity"),
    ("price-cents", {"price": "0.355"}, ValueError, "price is 0.355"),
    ("price-positive", {"price": 0}, ValueError, "price must be greater than zero"),
    ("price-type", {"price": 0.35}, TypeError, "price"),
    ("spread-type", {"spread": "legs"}, TypeError, "spread must be an iterable"),
    ("one-leg", {"spread": contract_legs()[:1]}, ValueError, "at least two legs"),
    ("leg-type", {"spread": legs_with("leg")}, TypeError, "spread[1] must be a mapping"),
    ("renamed-key", {"spread": legs_with(renamed())}, ValueError, "renamed 'option_type'"),
    ("unknown-key", {"spread": legs_with(contract_leg(note=1))}, ValueError, "unknown key 'note'"),
    (
        "both-forms",
        {"spread": legs_with(id_leg(strike=STRIKE))},
        ValueError,
        "not both",
    ),
    (
        "neither-form",
        {"spread": legs_with({"effect": "open", "action": "buy", "ratio_quantity": 1})},
        ValueError,
        "must give option_id or its contract",
    ),
    (
        "missing-key",
        {"spread": legs_with(missing_effect())},
        ValueError,
        "missing the key 'effect'",
    ),
    (
        "strike-type",
        {"spread": legs_with(contract_leg(127.5))},
        TypeError,
        "spread[1].strike",
    ),
    (
        "option-type",
        {"spread": legs_with(contract_leg(SECOND_STRIKE, option_type="both"))},
        ValueError,
        "spread[1].option_type",
    ),
    (
        "effect",
        {"spread": legs_with(contract_leg(SECOND_STRIKE, effect="opened"))},
        ValueError,
        "spread[1].effect",
    ),
    (
        "action",
        {"spread": legs_with(contract_leg(SECOND_STRIKE, action="short"))},
        ValueError,
        "spread[1].action",
    ),
    (
        "ratio-quantity",
        {"spread": legs_with(contract_leg(SECOND_STRIKE, ratio_quantity=0))},
        ValueError,
        "spread[1].ratio_quantity",
    ),
    (
        "repeat-contract",
        {"spread": [contract_leg("122.5"), contract_leg("122.50", action="sell")]},
        ValueError,
        "spread[0] and spread[1] name the same option",
    ),
    (
        "repeat-id",
        {"spread": [id_leg(), id_leg(OPTION_ID.upper(), action="sell")]},
        ValueError,
        "spread[0] and spread[1] name the same option",
    ),
    ("account-number", {"account_number": "AB 12"}, ValueError, "account_number"),
    ("account-number-type", {"account_number": 12345}, TypeError, "account_number"),
    ("time-in-force", {"time_in_force": "day"}, ValueError, "time_in_force"),
    (
        "price-none",
        {"price": None},
        TypeError,
        "price must be a Decimal, a str or an int, not NoneType",
    ),
]


# Each case runs on order_option_spread and on one wrapper, the two alternating by case.
WRAPPERS = ("order_option_credit_spread", "order_option_debit_spread")
STAGE_ONE_CALLS = [
    pytest.param(name, case[1:], id=f"{case[0]}-{name}")
    for index, case in enumerate(STAGE_ONE)
    for name in ("order_option_spread", WRAPPERS[index % 2])
]


@pytest.mark.parametrize(("name", "case"), STAGE_ONE_CALLS)
def test_each_stage_one_refusal_sends_nothing(
    client: Client, http: HttpMock, name: str, case: tuple[dict[str, Any], type[Exception], str]
):
    overrides, error, part = case

    with pytest.raises(error) as raised:
        place(client, name, **overrides)

    assert type(raised.value) is error
    assert part in str(raised.value)
    assert http.calls == []


@pytest.mark.parametrize(
    ("direction", "error"), [("both", ValueError), ("CREDIT", ValueError), (None, TypeError)]
)
def test_a_direction_order_option_spread_refuses_sends_nothing(
    client: Client, http: HttpMock, direction: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^direction"):
        place(client, "order_option_spread", direction=direction)

    assert http.calls == []


def test_a_refused_direction_names_its_value_and_the_accepted_ones(client: Client):
    with pytest.raises(
        ValueError, match=r"^direction must be one of 'credit', 'debit', not 'both'$"
    ):
        place(client, "order_option_spread", direction="both")


# Pass 1: a lookup's input refusal of any leg, before any leg's request

BAD_DATE = contract_leg(SECOND_STRIKE, expiration_date="2026-1-2", action="sell")
BAD_ID = id_leg("not-an-option-id", action="sell")


@pytest.mark.parametrize(
    ("legs", "argument"),
    [
        ([contract_leg(), BAD_DATE], "expiration_date"),
        ([BAD_DATE, contract_leg()], "expiration_date"),
        ([id_leg(), BAD_ID], "option_id"),
        ([BAD_ID, id_leg()], "option_id"),
    ],
    ids=["date-last", "date-first", "id-last", "id-first"],
)
@pytest.mark.parametrize("name", ["order_option_spread", "order_option_debit_spread"])
def test_a_lookup_input_refusal_of_any_leg_sends_nothing(
    client: Client, http: HttpMock, legs: list[object], argument: str, name: str
):
    with pytest.raises(ValueError, match=argument):
        place(client, name, spread=legs)

    assert http.calls == []


# After the lookups, before the account read


@pytest.mark.parametrize("name", ["order_option_spread", "order_option_credit_spread"])
def test_mixed_legs_finding_one_option_are_refused_after_the_lookups(
    client: Client, http: HttpMock, name: str
):
    answer_contract_lookups(http)
    answer_by_id(http, OPTION_ID)
    answer_listing(http)
    answer_post(http)

    with pytest.raises(ValueError, match=r"^spread\[0\] and spread\[1\] name the same option; "):
        place(client, name, spread=[contract_leg(), id_leg(action="sell")])

    assert requests(http) == [INSTRUMENT_READ, search(STRIKE), by_id_read(OPTION_ID)]
    assert account_reads(http) == []
    assert posts(http) == []


@pytest.mark.parametrize("name", ["order_option_spread", "order_option_debit_spread"])
def test_an_id_leg_of_another_symbol_is_refused_after_the_lookups(
    client: Client, http: HttpMock, name: str
):
    answer_contract_lookups(http)
    answer_by_id(http, FOREIGN_ID)
    answer_listing(http)
    answer_post(http)

    with pytest.raises(
        ValueError,
        match=r"^spread\[1\] names an option of 'MSFT', which is not on 'AAPL''s tradable chain$",
    ):
        place(client, name, spread=[contract_leg(), id_leg(FOREIGN_ID, action="sell")])

    assert requests(http) == [
        INSTRUMENT_READ,
        search(STRIKE),
        by_id_read(FOREIGN_ID),
        INSTRUMENT_READ,
    ]
    assert account_reads(http) == []
    assert posts(http) == []


def answer_expired_second_leg(http: HttpMock) -> None:
    """Serve the contract lookups, the second option's record as expired, the listing, the POST.

    The state is synthetic: every captured option record is "active".
    """
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, json={**second_record(), "state": "expired"})
    answer_listing(http)
    answer_post(http)


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_spread_with_an_inactive_opening_id_leg_sends_no_account_read_and_no_post(
    client: Client, http: HttpMock, name: str
):
    answer_expired_second_leg(http)

    with pytest.raises(InactiveOptionError):
        place(
            client, name, spread=[contract_leg(), id_leg(SECOND_ID, action="sell", effect="open")]
        )

    assert requests(http) == [INSTRUMENT_READ, search(STRIKE), by_id_read(SECOND_ID)]
    assert account_reads(http) == []
    assert posts(http) == []


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_spread_with_an_inactive_closing_id_leg_sends_its_post(
    client: Client, http: HttpMock, name: str
):
    answer_expired_second_leg(http)

    order = place(
        client, name, spread=[contract_leg(), id_leg(SECOND_ID, action="sell", effect="close")]
    )

    assert isinstance(order, OptionOrder)
    sent = posts(http)
    assert len(sent) == 1
    _, _, body = sent[0]
    assert body["legs"][1]["position_effect"] == "close"
