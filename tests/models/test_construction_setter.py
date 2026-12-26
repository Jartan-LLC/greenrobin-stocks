"""The model base's construction setter: the one way to set a value past a frozen guard."""

import dataclasses
import re
from pathlib import Path
from types import MappingProxyType

import pytest

import greenrobin_stocks
from greenrobin_stocks._models.base import Model, build, set_at_construction, text_field
from tests.models.samples import SampleOrder

pytestmark = pytest.mark.unit

# Written out rather than read from the package, so a wrong URL there fails the pins.
BUG = re.escape(
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)
NOT_SETTABLE = f"not a declared field, raw or a private name; {BUG}$"
NOT_MODEL = f"expected a model or a frozen dataclass instance; {BUG}$"


@dataclasses.dataclass(frozen=True)
class FrozenPair:
    option: str
    quote: str | None
    _raw: object = dataclasses.field(init=False, default=None)


@dataclasses.dataclass
class PlainPair:
    option: str


class Remembering(Model):
    symbol: str | None = text_field()


# Each accepted target is set


def test_a_declared_field_is_set_and_raw_kept():
    payload = {"symbol": "ABCD"}
    order = build(SampleOrder, payload)

    set_at_construction(order, side="buy")

    assert order.side == "buy"
    assert order.symbol == "ABCD"
    assert order.raw is payload


def test_raw_is_set_to_the_given_mapping():
    order = build(SampleOrder, {"symbol": "ABCD", "side": "buy"})
    answer = {"symbol": "abcd", "extra": 1}

    set_at_construction(order, raw=answer)

    assert order.raw is answer
    assert (order.symbol, order.side) == ("ABCD", "buy")


def test_a_private_name_is_set():
    model = build(Remembering, {})

    set_at_construction(model, _asked_symbol="ABCD")

    assert vars(model)["_asked_symbol"] == "ABCD"


def test_a_frozen_dataclass_field_is_set():
    pair = FrozenPair("an option", None)
    snapshot = MappingProxyType({"chain_id": "abc"})

    set_at_construction(pair, _raw=snapshot, quote="a quote")

    assert pair._raw is snapshot
    assert pair.quote == "a quote"


def test_several_names_are_set_in_one_call():
    order = build(SampleOrder, {})
    answer = {"symbol": "abcd"}

    set_at_construction(order, symbol="ABCD", side="sell", raw=answer, _note="kept")

    assert (order.symbol, order.side, order.raw) == ("ABCD", "sell", answer)
    assert vars(order)["_note"] == "kept"


def test_a_value_is_set_as_given():
    order = build(SampleOrder, {})
    value = object()

    set_at_construction(order, symbol=value)

    assert order.symbol is value


# Anything else is refused


def test_an_undeclared_public_name_is_refused():
    order = build(SampleOrder, {})

    with pytest.raises(TypeError, match=rf"^SampleOrder\.quantity: {NOT_SETTABLE}"):
        set_at_construction(order, quantity="1")


@pytest.mark.parametrize("name", ["_payload", "__dict__", "__x"])
def test_the_payload_attribute_and_dunder_names_are_refused(name: str):
    order = build(SampleOrder, {})

    with pytest.raises(TypeError, match=rf"^SampleOrder\.{re.escape(name)}: {NOT_SETTABLE}"):
        set_at_construction(order, **{name: "x"})


@pytest.mark.parametrize("name", ["chain_id", "_other", "raw"])
def test_a_name_that_is_not_a_field_of_a_frozen_dataclass_is_refused(name: str):
    pair = FrozenPair("an option", None)

    with pytest.raises(
        TypeError, match=rf"^FrozenPair\.{name}: not a field of the dataclass; {BUG}$"
    ):
        set_at_construction(pair, **{name: "x"})


@pytest.mark.parametrize(
    ("instance", "type_name"),
    [(PlainPair("an option"), "PlainPair"), (object(), "object"), (SampleOrder, "type")],
    ids=["non-frozen dataclass", "plain object", "model class"],
)
def test_an_object_that_is_not_a_frozen_dataclass_is_refused(instance: object, type_name: str):
    with pytest.raises(TypeError, match=rf"^{type_name}: {NOT_MODEL}"):
        set_at_construction(instance, option="x")


def test_an_object_is_refused_even_with_no_name_to_set():
    with pytest.raises(TypeError, match=rf"^PlainPair: {NOT_MODEL}"):
        set_at_construction(PlainPair("an option"))


def test_a_refused_call_sets_nothing():
    payload = {"symbol": "ABCD"}
    order = build(SampleOrder, payload)

    with pytest.raises(TypeError, match=rf"^SampleOrder\.quantity: {NOT_SETTABLE}"):
        set_at_construction(order, symbol="WXYZ", raw={}, quantity="1")

    assert order.symbol == "ABCD"
    assert order.raw is payload


def test_plain_assignment_still_raises():
    order = build(SampleOrder, {})
    pair = FrozenPair("an option", None)
    set_at_construction(order, symbol="ABCD")
    set_at_construction(pair, quote="a quote")

    with pytest.raises(dataclasses.FrozenInstanceError, match="symbol"):
        order.symbol = "WXYZ"  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(dataclasses.FrozenInstanceError, match="quote"):
        pair.quote = "another"  # pyright: ignore[reportAttributeAccessIssue]


# Only the model base writes past a freeze


def test_only_the_model_base_writes_past_a_freeze():
    root = Path(greenrobin_stocks.__file__).parent

    writers = sorted(
        path.relative_to(root)
        for path in root.rglob("*.py")
        if "object.__setattr__" in path.read_text(encoding="utf-8")
    )

    assert writers == [Path("_models/model.py")]
