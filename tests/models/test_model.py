"""The model base's rules, proved on sample models: no test here makes a request or needs a
client.
"""

import copy
import dataclasses
import re
from decimal import Decimal
from typing import Any, ClassVar, cast

import pytest

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    build,
    model_field,
    model_list_field,
    text_field,
)
from tests.models.samples import SampleExecution, SampleOrder
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

ANSWER_PATTERN = re.escape(ANSWER_CLAUSE)


def field_names(model: type[Model]) -> list[str]:
    # Model applies the dataclass at run time, which pyright doesn't see.
    return [field.name for field in dataclasses.fields(cast("Any", model))]


def payload_with(field: str, value: object) -> dict[str, object]:
    """A payload with ``field`` set to ``value``, or left out when ``value`` is ``REMOVED``."""
    return {} if value is REMOVED else {field: value}


# Declared fields read by attribute; an undeclared one raises


def test_declared_fields_read_as_sent():
    order = build(SampleOrder, {"symbol": "ABCD", "side": "buy"})

    assert order.symbol == "ABCD"
    assert order.side == "buy"


def test_an_undeclared_field_raises_attribute_error():
    order = build(SampleOrder, {"symbol": "ABCD", "quantity": "5"})

    with pytest.raises(AttributeError, match="quantity"):
        order.quantity  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # noqa: B018


# Missing, null and "" read None; anything else is present


@pytest.mark.parametrize("field", ["symbol", "execution", "executions"])
@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["missing", "null", "empty"])
def test_missing_null_and_empty_read_none(field: str, absent: object):
    order = build(SampleOrder, payload_with(field, absent))

    assert getattr(order, field) is None


def test_blank_text_empty_list_and_empty_object_are_present():
    order = build(SampleOrder, {"symbol": " ", "executions": [], "execution": {}})

    assert order.symbol == " "
    assert order.executions == []
    assert isinstance(order.execution, SampleExecution)
    assert (order.execution.symbol, order.execution.side) == (None, None)


# A text field reads only a string


@pytest.mark.parametrize("value", [5, 0, 0.0, True, False, {}, []])
def test_a_text_field_refuses_a_value_that_is_not_a_string(value: object):
    with pytest.raises(
        UnreadableFieldError, match=rf"^SampleOrder\.symbol: expected a string; {ANSWER_PATTERN}$"
    ):
        build(SampleOrder, {"symbol": value})


# Unknown keys build and stay reachable through .raw


def test_unknown_keys_build_and_are_reachable_through_raw():
    extras: dict[str, object] = {
        "venue": "XNAS",
        "fees": "0.02",
        "count": 3,
        "note": None,
        "detail": {"kind": "sample"},
        "legs": [{"kind": "sample"}],
    }

    order = build(SampleOrder, {"symbol": "ABCD", **extras})

    assert order.symbol == "ABCD"
    for key, value in extras.items():
        assert order.raw[key] == value


def test_an_unknown_key_named_raw_leaves_raw_the_whole_payload():
    payload = {"symbol": "ABCD", "raw": "sample"}

    order = build(SampleOrder, payload)

    assert order.raw is payload
    assert order.raw["raw"] == "sample"


# The declaration checks: a bad declaration fails when its class is defined


def test_a_field_named_raw_is_refused():
    with pytest.raises(TypeError, match=r"^Bad\.raw: "):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            raw: str | None = text_field()  # pyright: ignore[reportIncompatibleMethodOverride, reportAssignmentType]


def test_a_field_named_payload_is_refused():
    with pytest.raises(TypeError, match=r"^Bad\._payload: "):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            _payload: str | None = text_field()  # pyright: ignore[reportIncompatibleVariableOverride]


def test_an_annotated_attribute_without_a_specifier_is_refused():
    with pytest.raises(TypeError, match=r"^Bad\.symbol: "):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            symbol: str | None


def test_an_annotated_attribute_set_to_another_value_is_refused():
    with pytest.raises(TypeError, match=r"^Bad\.count: "):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            count: int = 5


@pytest.mark.parametrize("specifier", [model_field, model_list_field])
@pytest.mark.parametrize("argument", [int, "SampleExecution", SampleExecution()])
def test_a_nested_field_whose_argument_is_not_a_model_class_is_refused(
    specifier: Any, argument: object
):
    with pytest.raises(TypeError, match=r"^Bad\.execution: "):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            execution: Any = specifier(argument)


def test_a_specifier_without_an_annotation_is_refused():
    with pytest.raises(TypeError, match=r"^Bad\.symbol: annotate the field with its type"):

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            symbol = text_field()


def test_a_class_variable_is_not_a_field():
    class Sample(SampleOrder):
        limit: ClassVar[int] = 5

    order = build(Sample, {"symbol": "ABCD", "limit": "x"})

    assert field_names(Sample) == [
        "symbol",
        "side",
        "execution",
        "executions",
    ]
    assert order.limit == 5


# .raw is the payload, as received and unchanged


def test_raw_is_the_payload_as_received():
    payload: dict[str, object] = {
        "symbol": "ABCD",
        "side": "",
        "execution": None,
        "count": 5,
        "ratio": 0.5,
        "price": Decimal("1.20"),
    }

    order = build(SampleOrder, payload)

    assert order.raw is payload
    assert order.raw == {
        "symbol": "ABCD",
        "side": "",
        "execution": None,
        "count": 5,
        "ratio": 0.5,
        "price": Decimal("1.20"),
    }
    assert "executions" not in order.raw
    assert [type(order.raw[key]) for key in ("count", "ratio", "price")] == [int, float, Decimal]


def test_building_leaves_the_payload_unchanged():
    payload: dict[str, object] = {
        "symbol": "ABCD",
        "side": "",
        "execution": {"symbol": "ABCD", "venue": "XNAS"},
        "executions": [{"symbol": "ABCD"}, {"side": None}],
        "legs": [{"kind": "sample"}],
    }
    before = copy.deepcopy(payload)

    build(SampleOrder, payload)

    assert payload == before


def test_a_model_constructed_directly_reads_as_built_from_an_empty_payload():
    order = SampleOrder()

    assert order.raw == {}
    assert [getattr(order, name) for name in field_names(SampleOrder)] == [None] * 4
    with pytest.raises(TypeError):
        order.raw["symbol"] = "ABCD"  # pyright: ignore[reportIndexIssue]
    assert SampleExecution().raw == {}


# Nested models and lists of them


def test_nested_objects_and_lists_read_as_models_with_their_own_raw():
    execution = {"symbol": "ABCD", "side": "buy"}
    first, second = {"symbol": "ABCD", "venue": "XNAS"}, {"side": "sell"}

    order = build(SampleOrder, {"execution": execution, "executions": [first, second]})

    assert isinstance(order.execution, SampleExecution)
    assert (order.execution.symbol, order.execution.side) == ("ABCD", "buy")
    assert order.execution.raw is execution
    assert type(order.executions) is list
    assert [type(item) for item in order.executions] == [SampleExecution, SampleExecution]
    assert [(item.symbol, item.side) for item in order.executions] == [
        ("ABCD", None),
        (None, "sell"),
    ]
    assert order.executions[0].raw is first
    assert order.executions[1].raw is second


@pytest.mark.parametrize("value", ["x", 5, [], [{"symbol": "ABCD"}]])
def test_a_nested_field_refuses_a_value_that_is_not_an_object(value: object):
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^SampleOrder\.execution: expected a JSON object; {ANSWER_PATTERN}$",
    ):
        build(SampleOrder, {"execution": value})


@pytest.mark.parametrize("value", [{}, {"symbol": "ABCD"}, "x", 5, ({"symbol": "ABCD"},)])
def test_a_list_field_refuses_a_value_that_is_not_a_list(value: object):
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^SampleOrder\.executions: expected a list of JSON objects; {ANSWER_PATTERN}$",
    ):
        build(SampleOrder, {"executions": value})


@pytest.mark.parametrize("element", [None, "", 5, "x", []])
def test_a_list_element_that_is_not_an_object_raises_naming_its_index(element: object):
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^SampleOrder\.executions\[1\]: expected a JSON object; {ANSWER_PATTERN}$",
    ):
        build(SampleOrder, {"executions": [{"symbol": "ABCD"}, element]})


# A payload that isn't an object


@pytest.mark.parametrize("payload", [[], [{"symbol": "ABCD"}], "x", None, 5])
def test_a_payload_that_is_not_an_object_raises_naming_the_model(payload: object):
    with pytest.raises(
        UnreadableFieldError, match=rf"^SampleOrder: expected a JSON object; {ANSWER_PATTERN}$"
    ):
        build(SampleOrder, payload)


# Printed form, equality, hashing, mutation and inheritance


def test_a_model_prints_as_an_object_without_its_values():
    order = build(SampleOrder, {"symbol": "ABCD"})

    assert repr(order) == object.__repr__(order)
    assert "ABCD" not in repr(order)


def test_models_compare_and_hash_by_identity():
    first = build(SampleOrder, {"symbol": "ABCD"})
    second = build(SampleOrder, {"symbol": "ABCD"})

    assert first == first  # noqa: PLR0124
    assert first != second
    assert hash(first) == object.__hash__(first)
    assert len({first, second}) == 2


def test_declared_fields_are_frozen():
    order = build(SampleOrder, {"symbol": "ABCD"})

    with pytest.raises(dataclasses.FrozenInstanceError):
        order.symbol = "WXYZ"  # pyright: ignore[reportAttributeAccessIssue]
    assert order.symbol == "ABCD"


def test_raw_cannot_be_set():
    payload = {"symbol": "ABCD"}
    order = build(SampleOrder, payload)

    with pytest.raises(AttributeError):
        order.raw = {}  # pyright: ignore[reportAttributeAccessIssue]
    assert order.raw is payload


def test_a_subclass_inherits_its_parents_fields_first():
    class SampleFill(SampleOrder):
        venue: str | None = text_field()

    fill = build(SampleFill, {"symbol": "ABCD", "venue": "XNAS"})

    assert field_names(SampleFill) == [
        "symbol",
        "side",
        "execution",
        "executions",
        "venue",
    ]
    assert (fill.symbol, fill.venue) == ("ABCD", "XNAS")
