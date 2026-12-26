"""The model base's one-field reader: one declared field of a payload, by build's own rule."""

import re
from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any, NoReturn, cast

import pytest

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    build,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
)
from greenrobin_stocks._models.model import read_field
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

OUTER_ID = "0a7e0000-0000-4000-8000-000000000001"
INNER_ID = "1aae0000-0000-4000-8000-000000000002"
# Written out rather than read from the package, so a wrong URL there fails the pins.
BUG = re.escape(
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)
UNDECLARED = f"not a field its model declares; {BUG}"


def no_further(name: str) -> str:
    """The pattern of a path refused for going on past a field that isn't a model_field."""
    return f"not a model_field, so the path can't go on to '{name}'; {BUG}"


class Inner(Model):
    code: str | None = text_field()
    id: str | None = id_field()


class Outer(Model):
    id: str | None = id_field()
    inner: Inner | None = model_field(Inner)
    inners: list[Inner] | None = model_list_field(Inner)
    size: Decimal | None = number_field()


class Untouchable(Mapping[str, Any]):
    """A payload that fails any read of its contents."""

    def __getitem__(self, key: str) -> NoReturn:
        raise AssertionError(key)

    def __iter__(self) -> Iterator[str]:
        raise AssertionError

    def __len__(self) -> int:
        raise AssertionError


def readable() -> dict[str, Any]:
    return {
        "id": OUTER_ID,
        "inner": {"code": "DOGE", "id": INNER_ID},
        "inners": [{"code": "BTC"}],
        "size": "1.50",
    }


# Each malformed step raises the message build raises there, unchained


@pytest.mark.parametrize(
    ("payload", "names", "message"),
    [
        pytest.param("not an object", ("id",), "Outer: expected a JSON object", id="payload"),
        pytest.param(
            ["not", "an", "object"],
            ("inner", "code"),
            "Outer: expected a JSON object",
            id="payload-list-nested-path",
        ),
        pytest.param(
            {"inner": "DOGE"}, ("inner", "code"), "Outer.inner: expected a JSON object", id="step"
        ),
        pytest.param(
            {"inner": ["DOGE"]},
            ("inner", "id"),
            "Outer.inner: expected a JSON object",
            id="step-list",
        ),
        pytest.param(
            {"inner": {"code": 5}},
            ("inner", "code"),
            "Outer.inner.code: expected a string",
            id="nested-leaf",
        ),
        pytest.param(
            {"inner": {"id": "not-a-uuid"}},
            ("inner", "id"),
            "Outer.inner.id: expected a hyphenated UUID",
            id="nested-id",
        ),
        pytest.param(
            {"id": "not-a-uuid"}, ("id",), "Outer.id: expected a hyphenated UUID", id="leaf"
        ),
        pytest.param({"id": 5}, ("id",), "Outer.id: expected a hyphenated UUID", id="leaf-number"),
        pytest.param(
            {"inner": {"code": 5}},
            ("inner",),
            "Outer.inner.code: expected a string",
            id="nested-model-as-leaf",
        ),
        pytest.param(
            {"inners": "BTC"},
            ("inners",),
            "Outer.inners: expected a list of JSON objects",
            id="list-as-leaf",
        ),
    ],
)
def test_a_malformed_step_raises_build_s_message(
    payload: Any, names: tuple[str, ...], message: str
):
    with pytest.raises(UnreadableFieldError) as built:
        build(Outer, payload)

    with pytest.raises(UnreadableFieldError) as read:
        read_field(Outer, payload, *names)

    assert str(read.value) == str(built.value) == f"{message}; {ANSWER_CLAUSE}"
    assert read.value.__cause__ is None
    assert read.value.__context__ is None


# A readable field reads as build reads it


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        pytest.param(("id",), OUTER_ID, id="id"),
        pytest.param(("size",), Decimal("1.50"), id="number"),
        pytest.param(("inner", "code"), "DOGE", id="nested-text"),
        pytest.param(("inner", "id"), INNER_ID, id="nested-id"),
    ],
)
def test_a_readable_field_reads_as_build_gives_it(names: tuple[str, ...], expected: object):
    payload = readable()
    model: Any = build(Outer, payload)
    for name in names:
        model = getattr(model, name)

    value = read_field(Outer, payload, *names)

    assert value == model == expected
    assert type(value) is type(expected)


def test_a_nested_model_field_reads_as_its_model():
    payload = readable()

    value = read_field(Outer, payload, "inner")

    assert isinstance(value, Inner)
    assert (value.code, value.id) == ("DOGE", INNER_ID)
    assert value.raw is payload["inner"]


def test_a_list_field_reads_as_its_models():
    payload = readable()

    value = read_field(Outer, payload, "inners")

    assert isinstance(value, list)
    [element] = cast("list[object]", value)
    assert isinstance(element, Inner)
    assert element.code == "BTC"


# An absent, null or "" value reads None, at the leaf and at a step before it


@pytest.mark.parametrize(
    ("payload", "names"),
    [
        pytest.param({}, ("id",), id="leaf-missing"),
        pytest.param({"id": None}, ("id",), id="leaf-null"),
        pytest.param({"id": ""}, ("id",), id="leaf-empty"),
        pytest.param({}, ("inner", "code"), id="step-missing"),
        pytest.param({"inner": None}, ("inner", "code"), id="step-null"),
        pytest.param({"inner": ""}, ("inner", "code"), id="step-empty"),
        pytest.param({"inner": {}}, ("inner", "code"), id="nested-leaf-missing"),
        pytest.param({"inner": {"code": None}}, ("inner", "code"), id="nested-leaf-null"),
        pytest.param({"inner": {"code": ""}}, ("inner", "code"), id="nested-leaf-empty"),
        pytest.param({"inner": None}, ("inner",), id="nested-model-null"),
    ],
)
def test_an_absent_value_reads_none(payload: Any, names: tuple[str, ...]):
    assert read_field(Outer, payload, *names) is None


# Only the path's field is read: an unreadable sibling stops build, not the reader


def test_unreadable_siblings_don_t_stop_a_nested_read():
    payload = {
        "id": "not-a-uuid",
        "inner": {"id": "not-a-uuid", "code": "DOGE"},
        "inners": "not a list",
        "size": "not a number",
    }
    with pytest.raises(UnreadableFieldError, match=r"^Outer\.id: "):
        build(Outer, payload)

    assert read_field(Outer, payload, "inner", "code") == "DOGE"


def test_unreadable_siblings_don_t_stop_a_top_level_read():
    payload = {"id": OUTER_ID, "inner": {"code": 5}, "size": "not a number"}
    with pytest.raises(UnreadableFieldError, match=r"^Outer\.inner\.code: "):
        build(Outer, payload)

    assert read_field(Outer, payload, "id") == OUTER_ID


# A path the model doesn't declare is the caller's defect: TypeError, nothing read


@pytest.mark.parametrize(
    ("names", "message"),
    [
        pytest.param((), rf"^Outer: name the field to read; {BUG}$", id="no-names"),
        pytest.param(("nope",), rf"^Outer\.nope: {UNDECLARED}$", id="undeclared"),
        pytest.param(
            ("inner", "nope"), rf"^Outer\.inner\.nope: {UNDECLARED}$", id="undeclared-nested"
        ),
        pytest.param(("raw",), rf"^Outer\.raw: {UNDECLARED}$", id="raw"),
        pytest.param(
            ("id", "code"), rf"^Outer\.id: {no_further('code')}$", id="through-a-kind-field"
        ),
        pytest.param(
            ("inners", "code"), rf"^Outer\.inners: {no_further('code')}$", id="through-a-list-field"
        ),
        pytest.param(
            ("inner", "code", "more"),
            rf"^Outer\.inner\.code: {no_further('more')}$",
            id="through-a-nested-kind-field",
        ),
    ],
)
@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(Untouchable(), id="mapping-never-read"),
        pytest.param("not an object", id="not-a-mapping"),
    ],
)
def test_a_bad_path_raises_type_error_before_reading(
    payload: object, names: tuple[str, ...], message: str
):
    with pytest.raises(TypeError, match=message):
        read_field(Outer, payload, *names)
