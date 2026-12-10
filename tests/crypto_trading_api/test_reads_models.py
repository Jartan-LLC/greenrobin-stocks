"""The read models: the v1 field names, their kinds, ``None`` and ``.raw``.

The models are read here with the model base's ``build``, from synthetic payloads in the
v1 shapes; the read tests check each method returns them. Every assertion is about
these models and fields, or a subset check.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import UnreadableFieldError
from greenrobin_stocks._crypto_trading_api.read_models import (
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    CryptoApiHolding,
    CryptoApiTradingPair,
)
from greenrobin_stocks._models.base import Model, build, declared_fields
from tests.declared_keys import assert_kept_in_raw

pytestmark = pytest.mark.unit

TEXT, NUMBER, TIMESTAMP = "text", "number", "timestamp"

# Each model's v1 fields and their kinds.
FIELDS: dict[type[Model], dict[str, str]] = {
    CryptoApiAccount: {
        "account_number": TEXT,
        "status": TEXT,
        "buying_power": NUMBER,
        "buying_power_currency": TEXT,
    },
    CryptoApiTradingPair: {
        "symbol": TEXT,
        "asset_code": TEXT,
        "quote_code": TEXT,
        "quote_increment": NUMBER,
        "asset_increment": NUMBER,
        "min_order_size": NUMBER,
        "max_order_size": NUMBER,
        "status": TEXT,
    },
    CryptoApiHolding: {
        "account_number": TEXT,
        "asset_code": TEXT,
        "total_quantity": NUMBER,
        "quantity_available_for_trading": NUMBER,
    },
    CryptoApiBidAsk: {
        "symbol": TEXT,
        "price": NUMBER,
        "bid_inclusive_of_sell_spread": NUMBER,
        "sell_spread": NUMBER,
        "ask_inclusive_of_buy_spread": NUMBER,
        "buy_spread": NUMBER,
        "timestamp": TIMESTAMP,
    },
    CryptoApiEstimatedPrice: {
        "symbol": TEXT,
        "side": TEXT,
        "price": NUMBER,
        "quantity": NUMBER,
        "bid_inclusive_of_sell_spread": NUMBER,
        "sell_spread": NUMBER,
        "ask_inclusive_of_buy_spread": NUMBER,
        "buy_spread": NUMBER,
        "timestamp": TIMESTAMP,
    },
}
FIELD_CASES = [
    pytest.param(model, name, kind, id=f"{model.__name__}.{name}")
    for model, fields in FIELDS.items()
    for name, kind in fields.items()
]
MODELS = [pytest.param(model, id=model.__name__) for model in FIELDS]

# A value each kind reads, what it reads as, and a value it can't read.
READS: dict[str, tuple[object, object, object]] = {
    TEXT: ("synthetic-text", "synthetic-text", 5),
    NUMBER: ("0.000000010", Decimal("0.000000010"), "1,000"),
    TIMESTAMP: (
        "2031-04-17T12:30:00Z",
        datetime(2031, 4, 17, 12, 30, tzinfo=UTC),
        "17 April 2031",
    ),
}


@pytest.mark.parametrize("model", MODELS)
def test_each_model_declares_its_v1_fields(model: type[Model]):
    assert set(FIELDS[model]) <= set(declared_fields(model))


@pytest.mark.parametrize(("model", "name", "kind"), FIELD_CASES)
def test_each_field_reads_its_kind(model: type[Model], name: str, kind: str):
    written, expected, _ = READS[kind]

    value = getattr(build(model, {name: written}), name)

    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.parametrize(("model", "name", "kind"), FIELD_CASES)
def test_an_unreadable_value_names_the_model_and_field_but_not_the_value(
    model: type[Model], name: str, kind: str
):
    unreadable = READS[kind][2]

    with pytest.raises(UnreadableFieldError) as raised:
        build(model, {name: unreadable})

    assert str(raised.value).startswith(f"{model.__name__}.{name}: expected")
    assert str(unreadable) not in str(raised.value)


@pytest.mark.parametrize(("model", "name", "kind"), FIELD_CASES)
@pytest.mark.parametrize("absent", ["missing", None, ""])
def test_an_absent_null_or_empty_field_reads_none(
    model: type[Model], name: str, kind: str, absent: str | None
):
    payload = {} if absent == "missing" else {name: absent}

    assert getattr(build(model, payload), name) is None


def test_a_decimal_string_keeps_every_digit_and_trailing_zero():
    pair = build(
        CryptoApiTradingPair,
        {
            "quote_increment": "0.010000",
            "asset_increment": "0.000000010",
            "min_order_size": "0.000001000",
            "max_order_size": "20.0000000000",
        },
    )

    # as_tuple() compares the digits and the exponent, so a lost trailing zero fails.
    assert pair.quote_increment is not None
    assert pair.quote_increment.as_tuple() == Decimal("0.010000").as_tuple()
    assert pair.asset_increment is not None
    assert pair.asset_increment.as_tuple() == Decimal("0.000000010").as_tuple()
    assert pair.min_order_size is not None
    assert pair.min_order_size.as_tuple() == Decimal("0.000001000").as_tuple()
    assert pair.max_order_size is not None
    assert pair.max_order_size.as_tuple() == Decimal("20.0000000000").as_tuple()


def test_a_json_number_reads_as_written():
    holding = build(
        CryptoApiHolding, {"total_quantity": 0.12345, "quantity_available_for_trading": 3}
    )

    assert holding.total_quantity == Decimal("0.12345")
    assert holding.quantity_available_for_trading == Decimal(3)


@pytest.mark.parametrize("model", MODELS)
def test_raw_is_the_payload_with_unknown_fields_reachable(model: type[Model]):
    payload = {"undeclared": "synthetic-undeclared", "fee_tier_status": {"fee_ratio": 0.5}}

    built = build(model, payload)

    assert built.raw is payload
    assert built.raw["undeclared"] == "synthetic-undeclared"


@pytest.mark.parametrize("model", MODELS)
def test_a_payload_that_isnt_an_object_names_the_model(model: type[Model]):
    with pytest.raises(UnreadableFieldError, match=f"^{model.__name__}: expected"):
        build(model, ["not", "an", "object"])


@pytest.mark.parametrize(
    ("model", "name", "value"),
    [
        (CryptoApiAccount, "status", "a_status_the_record_doesnt_list"),
        (CryptoApiTradingPair, "status", "halted"),
        (CryptoApiEstimatedPrice, "side", "both"),
    ],
)
def test_a_status_or_side_reads_as_given_even_when_unlisted(
    model: type[Model], name: str, value: str
):
    assert getattr(build(model, {name: value}), name) == value


def test_the_accounts_tax_withholding_values_are_no_attributes_and_stay_in_raw_as_sent():
    sent = {"is_subject_to_tax_withholding": False, "tax_withholding_status": "synthetic-status"}

    read = build(CryptoApiAccount, {"account_number": "SYNTHETIC1", "status": "active", **sent})

    assert_kept_in_raw(CryptoApiAccount, read, sent)
