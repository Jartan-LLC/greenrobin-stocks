"""The futures and event-contract models name their fields in snake_case, read from camelCase keys.

Each model is built from its recorded-shape fixture, whose keys are Robinhood's camelCase
ones. A renamed field reads only its declared camelCase key: a payload that also sends the
snake_case key keeps it in ``.raw`` and nowhere else, and a payload sending only the
snake_case key reads the field as ``None``. Expected values are written out here, not read
back from the payloads.
"""

import datetime
from typing import Any

import pytest

from greenrobin_stocks import (
    EventContractAccount,
    EventContractOrder,
    EventContractOrderLeg,
    EventContractPosition,
    FuturesAccount,
    FuturesContract,
    FuturesOrder,
)
from greenrobin_stocks._models.base import Model, UnreadableFieldError, build
from tests.futures.fixtures import event_contract_payloads as events, futures_payloads as futures

pytestmark = pytest.mark.unit

OTHER_ID = "f0f0f0f0-0000-4000-8000-0000000000ff"
DERIVATIVES_NUMBER = "8SYN00002"


def event_leg(**fields: Any) -> dict[str, Any]:
    """One leg, as an event-contract order's ``orderLegs`` holds it."""
    [leg] = events.order()["orderLegs"]
    return {**leg, **fields}


# model -> (its recorded-shape payload, {snake_case attribute: (camelCase key, value read)}).
CASES: dict[type[Model], tuple[dict[str, Any], dict[str, tuple[str, object]]]] = {
    FuturesContract: (
        futures.contract(),
        {
            "product_id": ("productId", futures.PRODUCT_ID),
            "display_symbol": ("displaySymbol", "/ESZ26"),
            "expiration_mmy": ("expirationMmy", "202612"),
            "settlement_date": ("settlementDate", datetime.date(2026, 12, 18)),
            "customer_last_close_date": ("customerLastCloseDate", datetime.date(2026, 12, 17)),
            "first_trade_date": ("firstTradeDate", datetime.date(2025, 9, 19)),
            "settlement_start_time": ("settlementStartTime", datetime.time(8, 30)),
        },
    ),
    FuturesAccount: (
        futures.account(),
        {
            "account_type": ("accountType", "FUTURES"),
            "rhs_account_number": ("rhsAccountNumber", futures.BROKERAGE_NUMBER),
            "rhf_account_number": ("rhfAccountNumber", futures.FUTURES_NUMBER),
        },
    ),
    FuturesOrder: (futures.order(), {"order_id": ("orderId", futures.ORDER_ID)}),
    EventContractAccount: (
        events.account(rhfAccountNumber=DERIVATIVES_NUMBER),
        {
            "account_type": ("accountType", "SWAP"),
            "rhs_account_number": ("rhsAccountNumber", events.BROKERAGE_NUMBER),
            "rhf_account_number": ("rhfAccountNumber", DERIVATIVES_NUMBER),
        },
    ),
    EventContractOrder: (
        events.order(),
        {
            "order_id": ("orderId", events.ORDER_ID),
            "position_effect_at_placement_time": ("positionEffectAtPlacementTime", "OPENING"),
        },
    ),
    EventContractOrderLeg: (
        event_leg(),
        {
            "contract_id": ("contractId", events.CONTRACT_ID),
            "order_side": ("orderSide", "BUY"),
        },
    ),
    EventContractPosition: (
        events.position(),
        {"contract_id": ("contractId", events.CONTRACT_ID)},
    ),
}

# A payload value for each renamed attribute, readable and unlike the fixture's.
OTHER_VALUES: dict[str, object] = {
    "product_id": OTHER_ID,
    "display_symbol": "/NQZ26",
    "expiration_mmy": "202703",
    "settlement_date": "2027-03-19",
    "customer_last_close_date": "2027-03-18",
    "first_trade_date": "2026-06-19",
    "settlement_start_time": "09:15",
    "account_type": "OTHER",
    "rhs_account_number": "5SYN09999",
    "rhf_account_number": "9SYN09999",
    "order_id": OTHER_ID,
    "position_effect_at_placement_time": "CLOSING",
    "contract_id": OTHER_ID,
    "order_side": "SELL",
}

RENAMES = [
    pytest.param(model, attribute, key, id=f"{model.__name__}.{attribute}")
    for model, (_, renamed) in CASES.items()
    for attribute, (key, _) in renamed.items()
]


@pytest.mark.parametrize("model", list(CASES), ids=lambda model: model.__name__)
def test_each_renamed_attribute_holds_its_camel_case_keys_value(model: type[Model]):
    payload, renamed = CASES[model]

    found = build(model, payload)

    assert {name: getattr(found, name) for name in renamed} == {
        name: value for name, (_, value) in renamed.items()
    }
    assert [key for key, _ in renamed.values() if hasattr(found, key)] == []
    assert found.raw is payload


def test_the_event_contract_orders_legs_read_their_camel_case_keys():
    found = build(EventContractOrder, events.order())

    assert found.order_legs is not None
    [leg] = found.order_legs
    assert (leg.contract_id, leg.order_side) == (events.CONTRACT_ID, "BUY")
    assert not hasattr(found, "orderLegs")


@pytest.mark.parametrize(("model", "attribute", "key"), RENAMES)
def test_with_both_keys_sent_the_camel_case_value_wins_and_raw_holds_both(
    model: type[Model], attribute: str, key: str
):
    payload, renamed = CASES[model]
    sent = {**payload, attribute: OTHER_VALUES[attribute]}

    found = build(model, sent)

    assert getattr(found, attribute) == renamed[attribute][1]
    assert found.raw is sent
    assert (found.raw[key], found.raw[attribute]) == (payload[key], OTHER_VALUES[attribute])


@pytest.mark.parametrize(("model", "attribute", "key"), RENAMES)
def test_with_only_the_snake_case_key_sent_the_attribute_is_none(
    model: type[Model], attribute: str, key: str
):
    payload, _ = CASES[model]
    sent = {name: value for name, value in payload.items() if name != key}
    sent[attribute] = OTHER_VALUES[attribute]

    found = build(model, sent)

    assert getattr(found, attribute) is None
    assert found.raw[attribute] == OTHER_VALUES[attribute]


def test_an_orders_legs_with_both_keys_read_the_camel_case_ones():
    leg = event_leg(contract_id=OTHER_ID, order_side="SELL")
    sent = events.order(order_legs=[], orderLegs=[leg])

    found = build(EventContractOrder, sent)

    assert found.order_legs is not None
    [read] = found.order_legs
    assert (read.contract_id, read.order_side) == (events.CONTRACT_ID, "BUY")
    assert read.raw is leg
    assert found.raw["order_legs"] == []


def test_an_orders_legs_with_only_snake_case_keys_read_none():
    leg = {"contract_id": OTHER_ID, "order_side": "SELL"}
    sent = events.order(order_legs=[event_leg()])
    del sent["orderLegs"]

    assert build(EventContractOrder, sent).order_legs is None

    found = build(EventContractOrder, events.order(orderLegs=[leg]))

    assert found.order_legs is not None
    [read] = found.order_legs
    assert (read.contract_id, read.order_side) == (None, None)
    assert read.raw is leg


@pytest.mark.parametrize(
    ("model", "payload", "path"),
    [
        pytest.param(
            FuturesOrder,
            futures.order(orderId="synthetic/id"),
            r"^FuturesOrder\.order_id: ",
            id="futures-order-id",
        ),
        pytest.param(
            FuturesContract,
            futures.contract(settlementStartTime="25:00"),
            r"^FuturesContract\.settlement_start_time: ",
            id="contract-time",
        ),
        pytest.param(
            FuturesAccount,
            futures.account(rhsAccountNumber=["5SYN"]),
            r"^FuturesAccount\.rhs_account_number: ",
            id="account-number",
        ),
        pytest.param(
            EventContractOrder,
            events.order(orderLegs=[None]),
            r"^EventContractOrder\.order_legs\[0\]: ",
            id="null-leg",
        ),
        pytest.param(
            EventContractOrder,
            events.order(orderLegs=[event_leg(contractId="x")]),
            r"^EventContractOrder\.order_legs\[0\]\.contract_id: ",
            id="leg-contract-id",
        ),
        pytest.param(
            EventContractPosition,
            events.position(contractId="x"),
            r"^EventContractPosition\.contract_id: ",
            id="position-contract-id",
        ),
    ],
)
def test_an_unreadable_renamed_field_is_named_by_its_attribute_path(
    model: type[Model], payload: dict[str, Any], path: str
):
    with pytest.raises(UnreadableFieldError, match=path):
        build(model, payload)
