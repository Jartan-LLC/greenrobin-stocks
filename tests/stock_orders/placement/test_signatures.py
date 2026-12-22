"""The order methods' signatures, the convention, no extras."""

import inspect
import re
import typing
from decimal import Decimal
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, StockOrder
from greenrobin_stocks._stock_orders import _placement
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.stock_orders.placement.support import (
    CALL_BY_NAME,
    KIND_MODULES,
    METHODS,
    answer_placement,
    taking,
)

pytestmark = pytest.mark.unit

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY
EMPTY = inspect.Parameter.empty


def tail() -> list[tuple[str, object, object]]:
    return [
        ("account_number", KEYWORD, None),
        ("time_in_force", KEYWORD, "gfd"),
        ("market_hours", KEYWORD, "regular_hours"),
        ("ref_id", KEYWORD, None),
    ]


def leading(*names: str) -> list[tuple[str, object, object]]:
    return [(name, POSITIONAL, EMPTY) for name in names]


TRAIL_TYPE = ("trail_type", KEYWORD, EMPTY)

# The signatures, each with time_in_force defaulting to "gfd".
SIGNATURES: dict[str, list[tuple[str, object, object]]] = {
    "order_buy_market": [*leading("symbol", "quantity"), *tail()],
    "order_sell_market": [*leading("symbol", "quantity"), *tail()],
    "order_buy_fractional_by_quantity": [*leading("symbol", "quantity"), *tail()],
    "order_sell_fractional_by_quantity": [*leading("symbol", "quantity"), *tail()],
    "order_buy_fractional_by_price": [*leading("symbol", "amount_in_dollars"), *tail()],
    "order_sell_fractional_by_price": [*leading("symbol", "amount_in_dollars"), *tail()],
    "order_buy_limit": [*leading("symbol", "quantity", "limit_price"), *tail()],
    "order_sell_limit": [*leading("symbol", "quantity", "limit_price"), *tail()],
    "order_buy_stop_loss": [*leading("symbol", "quantity", "stop_price"), *tail()],
    "order_sell_stop_loss": [*leading("symbol", "quantity", "stop_price"), *tail()],
    "order_buy_stop_limit": [
        *leading("symbol", "quantity", "limit_price", "stop_price"),
        *tail(),
    ],
    "order_sell_stop_limit": [
        *leading("symbol", "quantity", "limit_price", "stop_price"),
        *tail(),
    ],
    "order_buy_trailing_stop": [
        *leading("symbol", "quantity", "trail_amount"),
        TRAIL_TYPE,
        *tail(),
    ],
    "order_sell_trailing_stop": [
        *leading("symbol", "quantity", "trail_amount"),
        TRAIL_TYPE,
        *tail(),
    ],
    "order_trailing_stop": [
        *leading("symbol", "quantity", "side", "trail_amount"),
        TRAIL_TYPE,
        *tail(),
    ],
    "order": [
        *leading("symbol", "quantity", "side"),
        ("limit_price", KEYWORD, None),
        ("stop_price", KEYWORD, None),
        *tail(),
    ],
}

NUMBER = Decimal | str | int
NUMBER_PARAMETERS = {"quantity", "amount_in_dollars", "limit_price", "stop_price", "trail_amount"}
CHOICE_PARAMETERS = {"side", "trail_type", "time_in_force", "market_hours"}
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
MIXINS = [
    pytest.param(_placement.SyncMethods, id="SyncMethods"),
    pytest.param(_placement.AsyncMethods, id="AsyncMethods"),
]
PLACEMENT_DIR = Path(_placement.__file__).parent
SIZE_NOQA = re.compile(r"noqa: [^\n]*\b(PLR0911|PLR0912|PLR0915|C901)\b")
ARGUMENTS_NOQA = re.compile(r"noqa: PLR0913(.*)$", re.MULTILINE)


def kind_mixins(mixin: type) -> list[type]:
    """The kind modules' mixins of ``mixin``'s driver, ``SyncMethods`` or ``AsyncMethods``."""
    return [getattr(module, mixin.__name__) for module in KIND_MODULES]


def described(method: object) -> list[tuple[str, object, object]]:
    parameters = list(inspect.signature(method).parameters.values())[1:]  # pyright: ignore[reportArgumentType] -- a method read with getattr
    return [(p.name, p.kind, p.default) for p in parameters]


def test_the_table_covers_every_method_of_the_calls():
    assert sorted(SIGNATURES) == sorted(METHODS)
    assert len(SIGNATURES) == 16


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_method_has_the_signature_of_the_table_on_both_clients(cls: type, name: str):
    assert described(getattr(cls, name)) == SIGNATURES[name]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_methods_annotations_resolve_to_the_contracts_types(cls: type, name: str):
    hints = typing.get_type_hints(getattr(cls, name))

    assert hints.pop("return") is StockOrder
    assert hints.pop("symbol") is str
    assert hints.pop("account_number") == (str | None)
    assert hints.pop("ref_id") == (str | None)
    for parameter, hint in hints.items():
        if parameter in NUMBER_PARAMETERS:
            optional = name == "order" and parameter in ("limit_price", "stop_price")
            assert hint == (NUMBER | None if optional else NUMBER), parameter
        else:
            assert parameter in CHOICE_PARAMETERS, parameter
            assert hint is str, parameter


@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_async_twin_is_a_coroutine_and_the_sync_one_isnt(name: str):
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))
    assert not inspect.iscoroutinefunction(getattr(Client, name))


@pytest.mark.parametrize("mixin", MIXINS)
def test_placements_own_order_methods_are_exactly_the_signature_table(mixin: type):
    own = {
        name
        for kind in kind_mixins(mixin)
        for name, value in vars(kind).items()
        if (name == "order" or name.startswith("order_")) and callable(value)
    }

    assert own == set(SIGNATURES)


@pytest.mark.parametrize(
    ("cls", "mixin"),
    [
        pytest.param(Client, _placement.SyncMethods, id="Client"),
        pytest.param(AsyncClient, _placement.AsyncMethods, id="AsyncClient"),
    ],
)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_client_method_is_placements(cls: type, mixin: type, name: str):
    owners = [vars(kind)[name] for kind in kind_mixins(mixin) if name in vars(kind)]

    assert owners == [getattr(cls, name)]


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("removed", ["extended_hours", "jsonify"])
def test_a_3_4_16_argument_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str, removed: str
):
    _, arguments, keywords = CALL_BY_NAME[name]
    flag = removed == "jsonify"

    with pytest.raises(TypeError, match=removed):
        getattr(client, name)(*arguments, **keywords, **{removed: not flag})

    assert http.calls == []


@pytest.mark.parametrize("name", taking("trail_type"))
def test_leaving_out_trail_type_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http)
    _, leading_arguments, _ = CALL_BY_NAME[name]

    with pytest.raises(TypeError, match="missing 1 required keyword-only argument: 'trail_type'"):
        getattr(client, name)(*leading_arguments)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_each_option_passed_by_position_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    _, arguments, keywords = CALL_BY_NAME[name]
    options = [
        keywords.get(option, value) for option, kind, value in SIGNATURES[name] if kind is KEYWORD
    ]

    for count in range(1, len(options) + 1):
        with pytest.raises(TypeError, match="positional argument"):
            getattr(client, name)(*arguments, *options[:count])

    assert http.calls == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_neither_client_has_round_price(cls: type):
    assert not hasattr(cls, "round_price")


def test_round_price_isnt_exported():
    assert "round_price" not in greenrobin_stocks.__all__


# The noqa rules (#19)


def placement_modules() -> list[Path]:
    return sorted(PLACEMENT_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", placement_modules(), ids=lambda p: p.name)
def test_no_placement_function_silences_a_branch_statement_or_return_rule(path: Path):
    assert not SIZE_NOQA.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", placement_modules(), ids=lambda p: p.name)
def test_every_argument_count_noqa_names_the_convention_rules(path: Path):
    for reason in ARGUMENTS_NOQA.findall(path.read_text(encoding="utf-8")):
        assert reason == " -- arguments fixed by the convention (A-1, A-2, A-4)"


def test_the_methods_with_more_arguments_than_ruff_allows_carry_the_noqa():
    source = "".join(
        Path(module.__file__ or "").read_text(encoding="utf-8") for module in KIND_MODULES
    )
    # Two twins per method over ruff's limit of five arguments after self.
    expected = 2 * sum(len(signature) > 5 for signature in SIGNATURES.values())

    assert len(ARGUMENTS_NOQA.findall(source)) == expected
