"""The order-id check every order area shares (A-5)."""

import ast
import inspect

import pytest

from greenrobin_stocks import _accounts
from greenrobin_stocks._accounts._records import tax_lots
from greenrobin_stocks._crypto import reads
from greenrobin_stocks._orders import ids
from greenrobin_stocks._orders.ids import check_order_id, is_order_id
from greenrobin_stocks._stock_orders import _history

pytestmark = pytest.mark.unit

TYPE_MESSAGE = "order_id must be a string"
VALUE_MESSAGE = "order_id must be one or more ASCII letters, digits or '-'"

NOT_STR = [None, 7, b"a"]
REFUSED = ["", "a/b", "%2e%2e", "a b", "a\n", "é"]
ACCEPTED = ["0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b", "a", "-", "ABC-123"]


# check_order_id


@pytest.mark.parametrize("value", NOT_STR)
def test_a_non_str_raises_the_one_type_error_without_the_value(value: object):
    with pytest.raises(TypeError) as raised:
        check_order_id(value)

    assert str(raised.value) == TYPE_MESSAGE
    assert repr(value) not in str(raised.value)


@pytest.mark.parametrize("value", REFUSED)
def test_a_refused_str_raises_the_one_value_error_without_the_value(value: str):
    with pytest.raises(ValueError, match=r"^order_id must be one or more") as raised:
        check_order_id(value)

    assert str(raised.value) == VALUE_MESSAGE
    assert repr(value) not in str(raised.value)
    if value:
        assert value not in str(raised.value)


@pytest.mark.parametrize("value", ACCEPTED)
def test_an_accepted_id_is_returned_as_the_same_object(value: str):
    assert check_order_id(value) is value


# is_order_id


@pytest.mark.parametrize(
    ("value", "expected"), [*((v, False) for v in REFUSED), *((v, True) for v in ACCEPTED)]
)
def test_the_predicate_agrees_with_the_check(value: str, expected: bool):
    try:
        check_order_id(value)
    except ValueError:
        checked = False
    else:
        checked = True

    assert is_order_id(value) is checked is expected


# The areas call the one check and the one pattern


def test_the_kept_names_are_the_one_check():
    assert _accounts.check_order_id is ids.check_order_id
    assert tax_lots.check_order_id is ids.check_order_id
    assert _history.check_order_id is ids.check_order_id


@pytest.mark.parametrize("value", [*REFUSED, *ACCEPTED])
def test_is_path_segment_agrees_with_the_predicate(value: str):
    assert reads.is_path_segment(value) is is_order_id(value)


def test_is_path_segment_calls_the_predicate():
    tree = ast.parse(inspect.getsource(reads.is_path_segment))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "is_order_id" in called
    assert reads.is_order_id is is_order_id


def test_the_module_imports_only_the_standard_library():
    tree = ast.parse(inspect.getsource(ids))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert imported <= {"re"}
