"""``StockOrderFilters`` follows ``StockOrder``: one key per field, typed as matching reads it.

The keys and their annotations are checked against what ``matching`` derives from the model at
import, so a field added to or retyped on ``StockOrder`` fails here until the type follows it.
Each client's ``find_stock_orders`` docstring lists the keys in turn, so it must follow the type.
"""

import datetime
import re
import typing
from decimal import Decimal
from typing import Unpack

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, StockOrderFilters
from greenrobin_stocks._models.base import Model
from greenrobin_stocks._stock_orders import _history
from greenrobin_stocks._stock_orders._history.matching import (
    _VALUE_TYPES,
    MATCHABLE,
    NONE_ONLY_FIELDS,
    NUMBER_FIELDS,
)

pytestmark = pytest.mark.unit

HINTS = typing.get_type_hints(StockOrderFilters)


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


def _documented_type(hint: object) -> str:
    """The text a ``find_stock_orders`` entry gives for a key typed ``hint``."""
    if hint == Decimal | str | int | None:
        return "a number: a ``Decimal``, ``str`` or ``int``."
    if hint is type(None):
        return "``None`` only."
    if hint == datetime.datetime | None:
        return "a ``datetime`` with a time zone."
    (value_type,) = [arg for arg in typing.get_args(hint) if arg is not type(None)]
    article = "an" if value_type is int else "a"
    return f"{article} ``{value_type.__name__}``."


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_the_docstring_lists_every_key_in_order_with_its_type(
    cls: type[Client] | type[AsyncClient],
):
    filters_entry = (cls.find_stock_orders.__doc__ or "").split("**filters:", 1)[1]
    entries = re.findall(
        r"^\s+- ``(\w+)``: (.+)$", filters_entry.split("Returns:", 1)[0], re.MULTILINE
    )

    expected = [
        (
            name,
            "a ticker, matched by its instrument." if name == "symbol" else _documented_type(hint),
        )
        for name, hint in HINTS.items()
    ]
    assert entries == expected


def test_the_type_is_exported_from_the_package_and_the_history():
    assert "StockOrderFilters" in greenrobin_stocks.__all__
    assert "StockOrderFilters" in _history.__all__
    assert greenrobin_stocks.StockOrderFilters is _history.StockOrderFilters
