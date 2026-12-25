"""``StockOrderFilters`` follows ``StockOrder``: one key per field, typed as matching reads it.

The keys and their annotations are checked against what ``matching`` derives from the model at
import, so a field added to or retyped on ``StockOrder`` fails here until the type follows it.
The class body names the keys that take only ``None``, so that list must follow the type too.
Each field key's entry is the field's ``StockOrder`` entry followed by the rule the key's type
adds, so the two can't drift.
"""

import datetime
import inspect
import re
import typing
from decimal import Decimal
from typing import Unpack

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, StockOrder, StockOrderFilters
from greenrobin_stocks._models.base import Model
from greenrobin_stocks._stock_orders import _history
from greenrobin_stocks._stock_orders._history.matching import (
    _VALUE_TYPES,
    MATCHABLE,
    NONE_ONLY_FIELDS,
    NUMBER_FIELDS,
)
from tests.docstring_attributes import attribute_entries

pytestmark = pytest.mark.unit

HINTS = typing.get_type_hints(StockOrderFilters)
# The rule a key adds to its field's meaning, by the field's value type. A Decimal key's rule is
# told once in the class body instead.
KEY_RULES: dict[type, str] = {
    datetime.datetime: " It needs a time zone.",
    int: " A ``bool`` is refused.",
}


def test_the_keys_are_the_matchable_names_and_none_is_required():
    assert set(StockOrderFilters.__annotations__) == MATCHABLE
    assert StockOrderFilters.__required_keys__ == frozenset()


def test_symbol_takes_a_str():
    assert HINTS["symbol"] is str


@pytest.mark.parametrize("name", sorted(MATCHABLE - {"symbol"}))
def test_each_field_key_is_typed_as_matching_reads_its_field(name: str):
    if name in NUMBER_FIELDS:
        expected: object = Decimal | str | int | None
    elif name in NONE_ONLY_FIELDS:
        expected = type(None)
    else:
        expected = _VALUE_TYPES[name] | None

    assert HINTS[name] == expected


def test_the_none_only_fields_are_the_list_and_model_fields():
    assert {"executions", "executed_notional"} <= NONE_ONLY_FIELDS
    assert {
        name
        for name, value_type in _VALUE_TYPES.items()
        if value_type is list or issubclass(value_type, Model)
    } == NONE_ONLY_FIELDS


def test_no_none_only_field_is_a_number_or_a_scalar():
    scalars = (str, bool, int, Decimal, datetime.datetime)
    assert all(not issubclass(_VALUE_TYPES[name], scalars) for name in NONE_ONLY_FIELDS)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_find_stock_orders_unpacks_the_filters(cls: type[Client] | type[AsyncClient]):
    hints = typing.get_type_hints(cls.find_stock_orders)

    assert hints["filters"] == Unpack[StockOrderFilters]


def test_the_class_body_names_exactly_the_none_only_keys():
    body = (inspect.getdoc(StockOrderFilters) or "").partition("Attributes:")[0]
    (sentence,) = [s for s in " ".join(body.split()).split(". ") if "takes only ``None``" in s]

    assert set(re.findall(r"``(\w+)``", sentence)) - {"None"} == NONE_ONLY_FIELDS


@pytest.mark.parametrize("name", sorted(MATCHABLE - {"symbol"}))
def test_each_field_key_entry_is_the_fields_stock_order_entry_and_its_types_rule(name: str):
    field_entry = dict(attribute_entries(StockOrder))[name]
    rule = KEY_RULES.get(_VALUE_TYPES[name], "")

    assert dict(attribute_entries(StockOrderFilters))[name] == field_entry + rule


def test_the_type_is_exported_from_the_package_and_the_history():
    assert "StockOrderFilters" in greenrobin_stocks.__all__
    assert "StockOrderFilters" in _history.__all__
    assert greenrobin_stocks.StockOrderFilters is _history.StockOrderFilters
