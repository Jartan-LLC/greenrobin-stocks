"""The option-order body (PD-6): every field, per kind and for two legs, compared whole."""

import json
import uuid
from decimal import Decimal

import pytest

from greenrobin_stocks._option_orders._placement import bodies
from greenrobin_stocks._option_orders._placement.bodies import (
    OrderLeg,
    build_order_body,
    new_ref_id,
)
from tests.option_orders.placement.support import ACCOUNT_URLS, OPTION_URL

pytestmark = pytest.mark.unit

ACCOUNT_URL = ACCOUNT_URLS[0]
OTHER_OPTION = "https://api.robinhood.com/options/instruments/0b6b3f7e-2a44-4c1d-9e3a-5f6a7b8c9d0e/"
REF_ID = "00000000-0000-4000-8000-000000000000"
LEG = {"position_effect": "open", "side": "buy", "ratio_quantity": 1, "option": OPTION_URL}


@pytest.fixture
def fixed_ref_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace ``new_ref_id`` through the module global the builder reads at each call."""
    monkeypatch.setattr(bodies, "new_ref_id", lambda: REF_ID)


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_limit_body():
    body = build_order_body(
        account_url=ACCOUNT_URL,
        direction="debit",
        time_in_force="gtc",
        legs=[OrderLeg("open", "buy", 1, OPTION_URL)],
        order_type="limit",
        trigger="immediate",
        quantity=Decimal(2),
        price=Decimal("0.35"),
    )

    assert body == {
        "account": ACCOUNT_URL,
        "direction": "debit",
        "time_in_force": "gtc",
        "legs": [LEG],
        "type": "limit",
        "trigger": "immediate",
        "price": "0.35",
        "quantity": "2",
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": REF_ID,
    }


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_stop_limit_body_carries_both_prices():
    body = build_order_body(
        account_url=ACCOUNT_URL,
        direction="credit",
        time_in_force="gfd",
        legs=[OrderLeg("close", "sell", 1, OPTION_URL)],
        order_type="limit",
        trigger="stop",
        quantity=Decimal(2),
        price=Decimal("0.30"),
        stop_price=Decimal("0.35"),
    )

    assert body == {
        "account": ACCOUNT_URL,
        "direction": "credit",
        "time_in_force": "gfd",
        "legs": [{**LEG, "position_effect": "close", "side": "sell"}],
        "type": "limit",
        "trigger": "stop",
        "price": "0.30",
        "stop_price": "0.35",
        "quantity": "2",
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": REF_ID,
    }


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_market_body_has_no_price_field():
    body = build_order_body(
        account_url=ACCOUNT_URL,
        direction="credit",
        time_in_force="gfd",
        legs=[OrderLeg("close", "sell", 1, OPTION_URL)],
        order_type="market",
        trigger="immediate",
        quantity=Decimal(1),
    )

    assert body == {
        "account": ACCOUNT_URL,
        "direction": "credit",
        "time_in_force": "gfd",
        "legs": [{**LEG, "position_effect": "close", "side": "sell"}],
        "type": "market",
        "trigger": "immediate",
        "quantity": "1",
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": REF_ID,
    }


@pytest.mark.usefixtures("fixed_ref_id")
def test_two_legs_are_sent_in_order_with_their_ratio_quantities():
    body = build_order_body(
        account_url=ACCOUNT_URL,
        direction="debit",
        time_in_force="gtc",
        legs=[OrderLeg("open", "buy", 1, OPTION_URL), OrderLeg("open", "sell", 2, OTHER_OPTION)],
        order_type="limit",
        trigger="immediate",
        quantity=Decimal(2),
        price=Decimal("0.35"),
    )

    assert body["legs"] == [
        LEG,
        {"position_effect": "open", "side": "sell", "ratio_quantity": 2, "option": OTHER_OPTION},
    ]
    assert '"ratio_quantity": 2,' in json.dumps(body)


@pytest.mark.parametrize(
    ("price", "quantity", "sent_price", "sent_quantity"),
    [("0.350", "2.0", "0.350", "2.0"), ("1E+1", "2", "10", "2"), ("0.05", "10", "0.05", "10")],
)
def test_numbers_are_sent_as_decimal_strings_with_the_callers_digits(
    price: str, quantity: str, sent_price: str, sent_quantity: str
):
    body = build_order_body(
        account_url=ACCOUNT_URL,
        direction="debit",
        time_in_force="gtc",
        legs=[OrderLeg("open", "buy", 1, OPTION_URL)],
        order_type="limit",
        trigger="immediate",
        quantity=Decimal(quantity),
        price=Decimal(price),
    )

    assert (body["price"], body["quantity"]) == (sent_price, sent_quantity)


@pytest.mark.usefixtures("fixed_ref_id")
def test_each_call_returns_a_new_dict():
    def build():
        return build_order_body(
            account_url=ACCOUNT_URL,
            direction="debit",
            time_in_force="gtc",
            legs=[OrderLeg("open", "buy", 1, OPTION_URL)],
            order_type="market",
            trigger="immediate",
            quantity=Decimal(1),
        )

    first, second = build(), build()

    assert first == second
    assert first is not second
    assert first["legs"] is not second["legs"]


def test_the_ref_id_is_a_fresh_uuid4_and_the_only_difference_between_two_bodies():
    def build():
        return build_order_body(
            account_url=ACCOUNT_URL,
            direction="debit",
            time_in_force="gtc",
            legs=[OrderLeg("open", "buy", 1, OPTION_URL)],
            order_type="limit",
            trigger="immediate",
            quantity=Decimal(2),
            price=Decimal("0.35"),
        )

    first, second = build(), build()

    for body in (first, second):
        ref_id = body["ref_id"]
        assert isinstance(ref_id, str)
        assert uuid.UUID(ref_id).version == 4
        assert str(uuid.UUID(ref_id)) == ref_id
    assert first["ref_id"] != second["ref_id"]
    assert {**first, "ref_id": None} == {**second, "ref_id": None}


def test_new_ref_id_gives_a_new_uuid4_each_call():
    first, second = new_ref_id(), new_ref_id()

    assert uuid.UUID(first).version == uuid.UUID(second).version == 4
    assert first != second
