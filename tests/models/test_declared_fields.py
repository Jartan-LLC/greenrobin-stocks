"""``declared_fields``: a model class's declared field names, read without a payload."""

from collections.abc import Iterator, Mapping

import pytest

from greenrobin_stocks._models.base import build, declared_fields, text_field
from tests.models.samples import SampleExecution, SampleOrder

pytestmark = pytest.mark.unit


class SampleNotedOrder(SampleOrder):
    note: str | None = text_field()


class RecordingPayload(Mapping[str, object]):
    """A payload that records every value read from it; iterating its keys reads none."""

    def __init__(self, items: dict[str, object]) -> None:
        self._items = items
        self.reads: list[str] = []

    def __getitem__(self, key: str) -> object:
        self.reads.append(key)
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


def test_the_names_are_the_declared_fields_in_declaration_order():
    assert declared_fields(SampleOrder) == ("symbol", "side", "execution", "executions")
    assert declared_fields(SampleExecution) == ("symbol", "side")


def test_a_subclass_lists_its_parents_fields_first():
    assert declared_fields(SampleNotedOrder) == (
        "symbol",
        "side",
        "execution",
        "executions",
        "note",
    )


def test_extra_and_missing_keys_are_derived_from_raw_without_reading_a_value():
    # GIVEN a model built from a payload with two keys it doesn't declare and two of its
    # declared keys left out
    payload = RecordingPayload(
        {"symbol": "ABCD", "side": "", "venue": "XNAS", "fee": {"amount": "0.00"}},
    )
    order = build(SampleOrder, payload)
    payload.reads.clear()

    # WHEN the drift is computed from its declared names and the keys of .raw
    declared = declared_fields(SampleOrder)
    received = set(order.raw)
    extra = received - set(declared)
    missing = [name for name in declared if name not in received]

    # THEN both sets are the payload's, and no value was read to find them
    assert extra == {"venue", "fee"}
    assert missing == ["execution", "executions"]
    assert payload.reads == []
