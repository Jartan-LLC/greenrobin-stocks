"""The choice check every order area shares (A-7): ``TypeError`` for the type, ``ValueError`` for the value."""

import ast
import inspect
import sys

import pytest

from greenrobin_stocks._crypto_trading_api import order_placement as official_placement
from greenrobin_stocks._option_orders._placement import checks as option_checks
from greenrobin_stocks._orders import choices
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._stock_orders._placement import checks as stock_checks

pytestmark = pytest.mark.unit

SIDES = ("buy", "sell")


class _AlwaysEqual(str):
    """A ``str`` whose own equality says it equals anything."""

    __slots__ = ()

    def __eq__(self, other: object) -> bool:
        return True

    def __hash__(self) -> int:
        return str.__hash__(self)


@pytest.mark.parametrize(
    ("value", "type_name"),
    [(1, "int"), (None, "NoneType"), (b"buy", "bytes"), (True, "bool")],
)
def test_a_value_that_isnt_a_str_raises_type_error_naming_its_type(
    value: object, type_name: str
) -> None:
    with pytest.raises(TypeError) as raised:
        check_choice(value, "side", SIDES)

    assert str(raised.value) == f"side must be a str, not {type_name}"


def test_a_str_outside_the_values_raises_value_error_listing_them() -> None:
    with pytest.raises(ValueError, match="side") as raised:
        check_choice("BUY", "side", SIDES)

    assert str(raised.value) == "side must be one of 'buy', 'sell', not 'BUY'"


@pytest.mark.parametrize("value", [" buy", "buy ", "Buy", ""])
def test_case_and_spacing_arent_normalized(value: str) -> None:
    with pytest.raises(ValueError, match="must be one of"):
        check_choice(value, "side", SIDES)


def test_an_accepted_value_returns_the_member() -> None:
    accepted = ("quantity", "price")
    # A value built at run time, so it isn't the member object itself.
    value = "".join(["pri", "ce"])

    result = check_choice(value, "amount_in", accepted)

    assert result == "price"
    assert result is accepted[1]


def test_a_str_subclass_cant_pass_by_its_own_equality() -> None:
    with pytest.raises(ValueError, match="amount_in must be one of 'quantity', 'price'"):
        check_choice(_AlwaysEqual("dollars"), "amount_in", ("quantity", "price"))


def test_a_str_subclass_with_a_members_text_gives_the_member_as_a_plain_str() -> None:
    result = check_choice(_AlwaysEqual("sell"), "side", SIDES)

    assert type(result) is str
    assert result is SIDES[1]


def test_every_order_area_calls_the_shared_check() -> None:
    assert stock_checks.check_choice is check_choice
    assert option_checks.check_choice is check_choice
    assert official_placement.check_choice is check_choice


def test_the_module_imports_only_the_standard_library() -> None:
    tree = ast.parse(inspect.getsource(choices))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert imported
    assert imported <= sys.stdlib_module_names
