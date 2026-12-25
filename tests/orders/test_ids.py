"""The order-id check every order area shares."""

import ast
import inspect

import pytest

from greenrobin_stocks._crypto import reads
from greenrobin_stocks._orders.ids import check_order_id, is_order_id

pytestmark = pytest.mark.unit

VALUE_MESSAGE = "order_id must be one or more ASCII letters, digits or '-', not {!r}"

NOT_STR = [
    pytest.param(None, "order_id must be a str, not NoneType", id="None"),
    pytest.param(7, "order_id must be a str, not int", id="int"),
    pytest.param(b"a", "order_id must be a str, not bytes", id="bytes"),
]
REFUSED = ["", "a/b", "%2e%2e", "a b", "a\n", "é"]
ACCEPTED = ["0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b", "a", "-", "ABC-123"]


# check_order_id


def test_an_int_raises_a_type_error_naming_its_type():
    with pytest.raises(TypeError) as raised:
        check_order_id(5)

    assert str(raised.value) == "order_id must be a str, not int"


# The exact message holds the argument's name and the value's type name only, which is the
# proof that the value stays out of it: a repr check can't hold for None ("NoneType").
@pytest.mark.parametrize(("value", "message"), NOT_STR)
def test_a_non_str_raises_a_type_error_naming_its_type_not_its_value(value: object, message: str):
    with pytest.raises(TypeError) as raised:
        check_order_id(value)

    assert str(raised.value) == message


@pytest.mark.parametrize("value", REFUSED)
def test_a_refused_str_raises_the_one_value_error_showing_the_value(value: str):
    with pytest.raises(ValueError, match=r"^order_id must be one or more") as raised:
        check_order_id(value)

    assert str(raised.value) == VALUE_MESSAGE.format(value)


class _Masked(str):
    def __repr__(self) -> str:
        return "<masked>"


def test_a_refused_str_subclass_shows_its_plain_repr_not_its_own():
    with pytest.raises(ValueError, match=r"^order_id must be one or more") as raised:
        check_order_id(_Masked("a/b"))

    assert str(raised.value) == VALUE_MESSAGE.format("a/b")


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


def test_the_crypto_id_check_calls_the_predicate():
    tree = ast.parse(inspect.getsource(reads.checked_crypto_id))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "is_order_id" in called
    assert vars(reads)["is_order_id"] is is_order_id
