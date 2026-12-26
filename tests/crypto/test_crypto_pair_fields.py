"""The pair's and currency's keys declared from the live reads, built from the copied fixture."""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any, cast

import pytest

from greenrobin_stocks import CryptoCurrency, CryptoCurrencyPair, UnreadableFieldError
from greenrobin_stocks._models.base import Model, build
from tests.crypto.support import fixture
from tests.declared_keys import assert_in_raw_only, assert_kept_in_raw, assert_last_declared_fields
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

EMPTY = [
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(..., id="absent"),
]

# Each key the pair declares from the live reads: the value sent, and the value read.
PAIR_KEYS: dict[str, tuple[object, object]] = {
    "display_symbol": ("DOGE", "DOGE"),
    "features": ([1, 7], [1, 7]),
    "is_stablecoin": (False, False),
    "market_orders_only": (False, False),
    "min_fee_order_quote_amount": ("1.00", Decimal("1.00")),
    "min_order_quote_amount": ("0.50", Decimal("0.50")),
    "order_book_default_zoom_index": (2, 2),
    "order_book_min_tick_size": ("0.000001", Decimal("0.000001")),
    "order_book_starting_bin_size": ("0.0001", Decimal("0.0001")),
    "order_book_zoom_multipliers": (["1", "2.5", "10"], [Decimal(1), Decimal("2.5"), Decimal(10)]),
    "price_stepper_increment": ("0.000001", Decimal("0.000001")),
    "quantity_stepper_increment": ("1", Decimal(1)),
    "supported_monetization_models": (
        ["synthetic-a", "synthetic-b"],
        ["synthetic-a", "synthetic-b"],
    ),
    "type": ("synthetic-type", "synthetic-type"),
}
CURRENCY_KEYS: dict[str, tuple[object, object]] = {
    "brand_color": ("C2A633", "C2A633"),
    "crypto_type": ("SYNTHETIC", "SYNTHETIC"),
    "display_code": ("DOGE", "DOGE"),
    "display_only": (False, False),
}
LISTS = ("features", "order_book_zoom_multipliers", "supported_monetization_models")


def pair() -> dict[str, Any]:
    return fixture("get_crypto_currency_pairs")["results"][0]


def emptied(record: dict[str, Any], names: Iterable[str], empty: object) -> dict[str, Any]:
    for name in names:
        record.pop(name, None)
        if empty is not ...:
            record[name] = empty
    return record


def test_a_pair_and_its_currencies_read_each_key_seen_set_live_with_its_kind():
    payload = pair()
    payload.update({name: value for name, (value, _) in PAIR_KEYS.items()})
    for side in ("asset_currency", "quote_currency"):
        payload[side].update({name: value for name, (value, _) in CURRENCY_KEYS.items()})

    model = build(CryptoCurrencyPair, payload)

    for name, (_, expected) in PAIR_KEYS.items():
        value = getattr(model, name)
        assert (value, type(value)) == (expected, type(expected)), name
    for currency in (model.asset_currency, model.quote_currency):
        assert isinstance(currency, CryptoCurrency)
        for name, (_, expected) in CURRENCY_KEYS.items():
            value = getattr(currency, name)
            assert (value, type(value)) == (expected, type(expected)), name
    assert [type(item) for item in model.order_book_zoom_multipliers or []] == [Decimal] * 3


@pytest.mark.parametrize(
    ("model", "keys"),
    [(CryptoCurrencyPair, PAIR_KEYS), (CryptoCurrency, CURRENCY_KEYS)],
    ids=["CryptoCurrencyPair", "CryptoCurrency"],
)
def test_the_keys_seen_set_live_are_the_models_last_declared_fields(
    model: type[Model], keys: dict[str, tuple[object, object]]
):
    assert_last_declared_fields(model, keys)


@pytest.mark.parametrize("empty", EMPTY)
def test_a_pairs_and_currencys_key_seen_set_live_reads_none_when_absent_null_or_empty(
    empty: object,
):
    payload = emptied(pair(), PAIR_KEYS, empty)
    emptied(payload["asset_currency"], CURRENCY_KEYS, empty)

    model = build(CryptoCurrencyPair, payload)

    for name in PAIR_KEYS:
        assert getattr(model, name) is None, name
    for name in CURRENCY_KEYS:
        assert getattr(model.asset_currency, name) is None, name


@pytest.mark.parametrize("name", LISTS)
def test_an_empty_list_reads_as_a_new_empty_list(name: str):
    payload = pair()
    payload[name] = []

    assert getattr(build(CryptoCurrencyPair, payload), name) == []


def test_a_feature_sent_as_a_whole_number_string_or_float_reads_as_the_count_kind_reads_it():
    payload = pair()
    payload["features"] = ["7", 7.0, 3]

    model = build(CryptoCurrencyPair, payload)

    assert model.features == [7, 7, 3]
    assert [type(item) for item in model.features or []] == [int] * 3


def test_a_multiplier_sent_as_a_json_number_reads_as_the_number_kind_reads_it():
    payload = pair()
    payload["order_book_zoom_multipliers"] = [1, "2.5", 0.5]

    model = build(CryptoCurrencyPair, payload)

    assert model.order_book_zoom_multipliers == [Decimal(1), Decimal("2.5"), Decimal("0.5")]


@pytest.mark.parametrize("name", LISTS)
def test_a_list_reads_as_a_new_list(name: str):
    payload = pair()
    payload[name] = list(cast("list[object]", PAIR_KEYS[name][0]))

    assert getattr(build(CryptoCurrencyPair, payload), name) is not payload[name]


def test_a_monetization_model_sent_as_an_empty_string_reads_as_one():
    payload = pair()
    payload["supported_monetization_models"] = ["synthetic-a", ""]

    model = build(CryptoCurrencyPair, payload)

    assert model.supported_monetization_models == ["synthetic-a", ""]


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        pytest.param("features", [1, "x"], "a list of whole numbers", id="features-not-a-number"),
        pytest.param("features", [1, None], "a list of whole numbers", id="features-null-item"),
        pytest.param("features", [1, ""], "a list of whole numbers", id="features-empty-item"),
        pytest.param("features", [1, True], "a list of whole numbers", id="features-boolean-item"),
        pytest.param("features", [1, 2.5], "a list of whole numbers", id="features-fraction"),
        pytest.param("features", 1, "a list of whole numbers", id="features-not-a-list"),
        pytest.param(
            "order_book_zoom_multipliers",
            ["1", "x"],
            "a list of decimal numbers",
            id="zoom-not-a-number",
        ),
        pytest.param(
            "order_book_zoom_multipliers",
            ["1", None],
            "a list of decimal numbers",
            id="zoom-null-item",
        ),
        pytest.param(
            "order_book_zoom_multipliers",
            ["1", ""],
            "a list of decimal numbers",
            id="zoom-empty-item",
        ),
        pytest.param(
            "order_book_zoom_multipliers", ["1", " 2"], "a list of decimal numbers", id="zoom-space"
        ),
        pytest.param(
            "supported_monetization_models", ["a", 1], "a list of strings", id="models-number"
        ),
        pytest.param(
            "supported_monetization_models", ["a", None], "a list of strings", id="models-null-item"
        ),
        pytest.param(
            "supported_monetization_models", "a", "a list of strings", id="models-not-a-list"
        ),
    ],
)
def test_a_list_holding_an_item_of_another_kind_raises_naming_the_field(
    name: str, value: object, expected: str
):
    payload = pair()
    payload[name] = value

    with pytest.raises(UnreadableFieldError) as raised:
        build(CryptoCurrencyPair, payload)

    assert str(raised.value) == f"CryptoCurrencyPair.{name}: expected {expected}; {ANSWER_CLAUSE}"


def test_the_pairs_null_or_empty_key_stays_in_raw():
    payload = pair()
    payload["alternate_settlement_currency_codes"] = []

    model = build(CryptoCurrencyPair, payload)

    assert_kept_in_raw(CryptoCurrencyPair, model, {"alternate_settlement_currency_codes": []})


@pytest.mark.parametrize("name", ["quote_fee", "tradability_by_account_type"])
def test_the_pairs_held_set_keys_stay_in_raw(name: str):
    payload = pair()
    payload[name] = {"synthetic_key": "synthetic value"}

    model = build(CryptoCurrencyPair, payload)

    assert_in_raw_only(CryptoCurrencyPair, model, {name: {"synthetic_key": "synthetic value"}})
