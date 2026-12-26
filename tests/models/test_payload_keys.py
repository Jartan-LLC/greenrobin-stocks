"""Payload keys: a model class names the keys its fields are read from where they differ."""

from typing import Any, cast

import pytest

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    build,
    declared_fields,
    id_field,
    model_field,
    model_list_field,
    text_field,
)
from greenrobin_stocks._models.model import declared_keys, read_field
from tests.models.samples import SampleExecution, SampleOrder
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

ORDER_ID = "0a7e0000-0000-4000-8000-000000000001"
CONTRACT_ID = "1aae0000-0000-4000-8000-000000000002"


class KeyedLeg(Model, keys={"contract_id": "contractId", "order_side": "orderSide"}):
    contract_id: str | None = id_field()
    order_side: str | None = text_field()


class KeyedOrder(Model, keys={"order_id": "orderId", "order_legs": "orderLegs"}):
    order_id: str | None = id_field()
    state: str | None = text_field()
    order_legs: list[KeyedLeg] | None = model_list_field(KeyedLeg)
    leg: KeyedLeg | None = model_field(KeyedLeg)


class NotedKeyedOrder(KeyedOrder, keys={"note_text": "noteText"}):
    note_text: str | None = text_field()


# build reads each field from its key


def test_a_keyed_field_reads_its_payload_key_and_raw_is_the_payload():
    payload: dict[str, Any] = {"orderId": ORDER_ID}

    order = build(KeyedOrder, payload)

    assert order.order_id == ORDER_ID
    assert order.raw is payload


def test_a_keyed_field_doesnt_read_a_key_named_as_its_attribute():
    order = build(KeyedOrder, {"order_id": ORDER_ID})

    assert order.order_id is None


def test_an_unkeyed_field_of_a_keyed_model_reads_its_own_name():
    order = build(KeyedOrder, {"orderId": ORDER_ID, "state": "filled"})

    assert order.state == "filled"


def test_a_nested_and_a_list_keyed_model_read_their_own_keys_and_keep_their_payloads():
    leg: dict[str, Any] = {"contractId": CONTRACT_ID, "orderSide": "buy"}
    payload: dict[str, Any] = {"orderLegs": [leg], "leg": leg}

    order = build(KeyedOrder, payload)

    assert order.order_legs is not None
    assert [(item.contract_id, item.order_side) for item in order.order_legs] == [
        (CONTRACT_ID, "buy")
    ]
    assert order.order_legs[0].raw is leg
    assert order.leg is not None
    assert (order.leg.contract_id, order.leg.order_side) == (CONTRACT_ID, "buy")


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        pytest.param({"orderId": "x"}, "KeyedOrder.order_id: expected a hyphenated UUID", id="top"),
        pytest.param(
            {"orderLegs": [{"contractId": "x"}]},
            "KeyedOrder.order_legs[0].contract_id: expected a hyphenated UUID",
            id="list-element",
        ),
        pytest.param(
            {"leg": {"contractId": "x"}},
            "KeyedOrder.leg.contract_id: expected a hyphenated UUID",
            id="nested",
        ),
        pytest.param(
            {"orderLegs": "x"},
            "KeyedOrder.order_legs: expected a list of JSON objects",
            id="list",
        ),
    ],
)
def test_an_unreadable_keyed_value_is_named_by_its_attribute_path(
    payload: dict[str, Any], message: str
):
    with pytest.raises(UnreadableFieldError) as caught:
        build(KeyedOrder, payload)

    assert str(caught.value) == f"{message}; {ANSWER_CLAUSE}"


# read_field resolves each step's key


def test_read_field_reads_a_keyed_field_by_its_key():
    assert read_field(KeyedOrder, {"orderId": ORDER_ID}, "order_id") == ORDER_ID
    assert read_field(KeyedOrder, {"order_id": ORDER_ID}, "order_id") is None


def test_read_field_reads_a_keyed_field_of_a_nested_keyed_model():
    payload = {"leg": {"contractId": CONTRACT_ID}}

    assert read_field(KeyedOrder, payload, "leg", "contract_id") == CONTRACT_ID


def test_read_field_builds_a_keyed_list_by_its_key():
    leg = {"orderSide": "sell"}

    legs = cast("list[KeyedLeg]", read_field(KeyedOrder, {"orderLegs": [leg]}, "order_legs"))

    assert [(item.order_side, item.raw is leg) for item in legs] == [("sell", True)]


def test_read_field_names_an_unreadable_keyed_value_by_its_attribute_path():
    with pytest.raises(UnreadableFieldError, match=r"^KeyedOrder\.leg\.contract_id: expected"):
        read_field(KeyedOrder, {"leg": {"contractId": "x"}}, "leg", "contract_id")


def test_read_field_takes_attribute_names_not_payload_keys():
    with pytest.raises(
        TypeError,
        match=(
            r"^KeyedOrder\.orderId: not a field its model declares; this is a bug in "
            r"greenrobin-stocks: report it at https://github\.com/Jartan-LLC/greenrobin-stocks/issues$"
        ),
    ):
        read_field(KeyedOrder, {"orderId": ORDER_ID}, "orderId")


# declared_keys


def test_declared_keys_follow_declared_fields_order():
    assert declared_fields(KeyedOrder) == ("order_id", "state", "order_legs", "leg")
    assert declared_keys(KeyedOrder) == ("orderId", "state", "orderLegs", "leg")


def test_an_unkeyed_models_declared_keys_are_its_declared_fields():
    assert declared_keys(SampleOrder) == declared_fields(SampleOrder)
    assert declared_keys(SampleExecution) == declared_fields(SampleExecution)


def test_a_subclass_inherits_its_bases_keys_and_adds_its_own():
    order = build(NotedKeyedOrder, {"orderId": ORDER_ID, "noteText": "kept"})

    assert (order.order_id, order.note_text) == (ORDER_ID, "kept")
    assert declared_keys(NotedKeyedOrder) == ("orderId", "state", "orderLegs", "leg", "noteText")


def test_a_subclass_without_keys_inherits_its_bases_keys():
    class PlainSubclass(KeyedOrder):
        extra: str | None = text_field()

    assert declared_keys(PlainSubclass) == ("orderId", "state", "orderLegs", "leg", "extra")
    assert build(PlainSubclass, {"orderId": ORDER_ID}).order_id == ORDER_ID


# The refusals at class definition


def test_keys_that_isnt_a_mapping_is_refused_naming_the_class():
    with pytest.raises(TypeError, match=r"^Refused: keys must map field names to payload keys"):

        class Refused(Model, keys=[("name", "Name")]):  # pyright: ignore[reportUnusedClass, reportArgumentType, reportGeneralTypeIssues]
            name: str | None = text_field()


def test_a_key_for_a_field_the_class_doesnt_declare_is_refused():
    with pytest.raises(TypeError, match=r"^Refused\.other: not a field the class declares"):

        class Refused(Model, keys={"other": "Other"}):  # pyright: ignore[reportUnusedClass]
            name: str | None = text_field()


@pytest.mark.parametrize("key", ["", 5, None])
def test_a_key_that_isnt_a_non_empty_string_is_refused(key: object):
    with pytest.raises(TypeError, match=r"^Refused\.name: the payload key must be a non-empty str"):

        class Refused(Model, keys={"name": key}):  # pyright: ignore[reportUnusedClass, reportArgumentType, reportGeneralTypeIssues]
            name: str | None = text_field()


def test_two_keyed_fields_reading_one_key_are_refused_naming_the_later():
    with pytest.raises(TypeError, match=r"^Refused\.second: reads the key 'Shared'"):

        class Refused(Model, keys={"first": "Shared", "second": "Shared"}):  # pyright: ignore[reportUnusedClass]
            first: str | None = text_field()
            second: str | None = text_field()


def test_a_keyed_field_reading_an_unkeyed_fields_name_is_refused():
    with pytest.raises(TypeError, match=r"^Refused\.second: reads the key 'first'"):

        class Refused(Model, keys={"second": "first"}):  # pyright: ignore[reportUnusedClass]
            first: str | None = text_field()
            second: str | None = text_field()


def test_a_subclass_field_reading_an_inherited_key_is_refused():
    with pytest.raises(TypeError, match=r"^Refused\.orderId: reads the key 'orderId'"):

        class Refused(KeyedOrder):  # pyright: ignore[reportUnusedClass]
            orderId: str | None = text_field()  # noqa: N815
