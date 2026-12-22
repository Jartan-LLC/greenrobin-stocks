"""The three spread methods' signatures on both clients.

Only this sub-package's three methods are checked; the whole-surface test checks the rest.
"""

import inspect
from collections.abc import Iterable, Mapping
from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncClient, Client, OptionOrder
from greenrobin_stocks._option_orders._spreads import methods
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.option_orders.spreads.support import METHOD_NAMES, Call, contract_legs

pytestmark = pytest.mark.unit

P = inspect.Parameter
NUMBER = Decimal | str | int
LEGS = Iterable[Mapping[str, object]]
EMPTY = P.empty

LEADING = {
    "order_option_spread": [
        ("symbol", str),
        ("quantity", NUMBER),
        ("direction", str),
        ("price", NUMBER),
    ],
    "order_option_credit_spread": [("symbol", str), ("quantity", NUMBER), ("price", NUMBER)],
    "order_option_debit_spread": [("symbol", str), ("quantity", NUMBER), ("price", NUMBER)],
}


def expected(name: str) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    leading = [(n, P.POSITIONAL_OR_KEYWORD, EMPTY, a) for n, a in LEADING[name]]
    return [
        ("self", P.POSITIONAL_OR_KEYWORD, EMPTY, EMPTY),
        *leading,
        ("spread", P.KEYWORD_ONLY, EMPTY, LEGS),
        ("account_number", P.KEYWORD_ONLY, None, str | None),
        ("time_in_force", P.KEYWORD_ONLY, "gfd", str),
        ("ref_id", P.KEYWORD_ONLY, None, str | None),
    ]


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_method_has_its_convention_signature(cls: type, name: str):
    signature = inspect.signature(getattr(cls, name))

    assert [
        (p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()
    ] == expected(name)
    assert signature.return_annotation is OptionOrder
    assert "jsonify" not in signature.parameters


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_method_follows_the_convention(cls: type, name: str):
    assert_follows_convention(getattr(cls, name))


def test_the_mixins_define_exactly_the_three_spread_order_methods():
    for mixin in (methods.SyncMethods, methods.AsyncMethods):
        assert sorted(n for n in vars(mixin) if n.startswith("order_")) == sorted(METHOD_NAMES)


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_only_the_async_mixins_methods_are_coroutine_functions(name: str):
    assert inspect.iscoroutinefunction(getattr(methods.AsyncMethods, name))
    assert not inspect.iscoroutinefunction(getattr(methods.SyncMethods, name))


# 3.4.16's call shapes on the 4.0.0 methods: (shape, the exception the call raises).
OLD_SHAPES: list[tuple[Call, type[Exception]]] = [
    (("order_option_spread", ("debit", "0.35", "aapl", 2, contract_legs()), {}), TypeError),
    (
        ("order_option_spread", ("debit", "0.35", "aapl", 2), {"spread": contract_legs()}),
        ValueError,
    ),
    (("order_option_credit_spread", ("0.35", "aapl", 2, contract_legs()), {}), TypeError),
    (
        ("order_option_debit_spread", ("0.35", "aapl", 2), {"spread": contract_legs()}),
        ValueError,
    ),
]


@pytest.mark.parametrize(
    ("shape", "error"),
    OLD_SHAPES,
    ids=[
        "spread-by-position",
        "direction-and-price-first",
        "wrapper-spread-by-position",
        "wrapper-price-first",
    ],
)
def test_a_3_4_16_call_shape_fails_and_sends_nothing(
    client: Client, http: HttpMock, shape: Call, error: type[Exception]
):
    name, positional, keywords = shape

    with pytest.raises(error) as raised:
        getattr(client, name)(*positional, **keywords)

    assert type(raised.value) is error
    assert http.calls == []
