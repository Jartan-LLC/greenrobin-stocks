"""Both crypto APIs raise the one ``UnusableCryptoDataError``, its field and reason typed.

An official-API placement whose pair has no usable increment raises the same class the app
crypto orders raise for unusable account, pair or quote data, naming the symbol as the caller
gave it and no pair id (the official pairs carry none), after the pair read alone. ``field``
and ``reason`` are typed by module-level ``Literal`` aliases of exactly the constants the raise
sites pass.
"""

import ast
import inspect
import typing
from types import ModuleType, NoneType
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, UnusableCryptoDataError, _crypto_trading_api
from greenrobin_stocks._crypto import order_checks, order_errors, placement, reads
from greenrobin_stocks._crypto.order_errors import (
    ABSENT_OR_NOT_POSITIVE,
    UnusableField,
    UnusableReason,
)
from greenrobin_stocks._crypto_trading_api import (
    order_errors as official_order_errors,
    order_placement,
)
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    PAIR_READ_PATH,
    PAIRS_URL,
    doge_pair,
    keyed,
    methods_sent,
    page,
    without,
)

pytestmark = pytest.mark.unit

# Padded and lower-cased, so the error shows it is the caller's text, not the one sent.
GIVEN = " doge-usd "

# Each official placement with valid arguments for the pair ``doge_pair`` serves.
PLACEMENTS: dict[str, dict[str, Any]] = {
    "order_crypto_api_market": {"quantity": "100", "side": "buy"},
    "order_crypto_api_limit": {
        "quantity_or_price": "100",
        "side": "buy",
        "limit_price": "0.123400",
        "amount_in": "quantity",
    },
    "order_crypto_api_stop_loss": {
        "quantity_or_price": "100",
        "side": "buy",
        "stop_price": "0.120000",
        "amount_in": "quantity",
        "time_in_force": "gtc",
    },
    "order_crypto_api_stop_limit": {
        "quantity_or_price": "100",
        "side": "buy",
        "limit_price": "0.123400",
        "stop_price": "0.120000",
        "amount_in": "quantity",
        "time_in_force": "gtc",
    },
}
UNUSABLE_VALUES = {"null": None, "zero": "0", "negative": "-0.000001"}
# A market order is checked against the asset increment only.
UNUSABLE = [
    pytest.param(
        method,
        increment,
        label,
        id=f"{method.removeprefix('order_crypto_api_')}-{increment}-{label}",
    )
    for method in PLACEMENTS
    for increment in ("asset_increment", "quote_increment")
    if increment == "asset_increment" or method != "order_crypto_api_market"
    for label in ("absent", *UNUSABLE_VALUES)
]

# Every field and reason constant the raise sites pass, by name, in the aliases' order.
FIELD_CONSTANTS = (
    "ACCOUNT_ID",
    "PAIR_ID",
    "PRICE_INCREMENT",
    "QUANTITY_INCREMENT",
    "QUOTE_CURRENCY",
    "ASK_PRICE",
    "BID_PRICE",
    "ASSET_INCREMENT",
    "QUOTE_INCREMENT",
)
REASON_CONSTANTS = (
    "NO_ID",
    "ABSENT_OR_NOT_POSITIVE",
    "ROUNDS_TO_ZERO",
    "TOO_LONG_TO_WRITE",
    "NO_USD_PAIR",
    "SEVERAL_USD_PAIRS",
)
# The modules that raise the error, and so must name each value by its constant.
RAISING_MODULES = (order_checks, placement, reads, order_placement)


def place(client: Client, method: str) -> object:
    arguments = PLACEMENTS[method]
    keywords = {"amount_in", "time_in_force"}
    positional = [value for name, value in arguments.items() if name not in keywords]
    options = {name: value for name, value in arguments.items() if name in keywords}
    return getattr(client, method)(GIVEN, *positional, **options)


def serve_unusable(http: HttpMock, increment: str, label: str) -> None:
    pair = (
        without(doge_pair(), increment)
        if label == "absent"
        else doge_pair(**{increment: UNUSABLE_VALUES[label]})
    )
    http.get(PAIRS_URL, query={"symbol": "DOGE-USD"}, json=page([pair]))


# The official API raises the app's class


@pytest.mark.parametrize(("method", "increment", "label"), UNUSABLE)
def test_an_official_placement_with_an_unusable_increment_raises_the_one_data_error(
    client: Client, http: HttpMock, method: str, increment: str, label: str
):
    # GIVEN the pair read answers with the increment the order needs absent, zero or negative
    serve_unusable(http, increment, label)

    # WHEN the order is placed for a padded, lower-case symbol
    with pytest.raises(UnusableCryptoDataError) as raised:
        place(keyed(client), method)

    # THEN the error names the symbol as given and the official pair's field, and only the pair
    # was read
    error = raised.value
    field = f"CryptoApiTradingPair.{increment}"
    assert (error.symbol, error.crypto_id, error.field, error.reason) == (
        GIVEN,
        None,
        field,
        ABSENT_OR_NOT_POSITIVE,
    )
    assert error.args == (
        f"cannot place a crypto order for {GIVEN!r}: {field} is absent, zero or negative",
    )
    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


def test_the_official_pair_error_class_is_gone():
    assert "UnusableCryptoDataError" in greenrobin_stocks.__all__
    assert "CryptoApiPairUnusableError" not in greenrobin_stocks.__all__
    assert "CryptoApiPairUnusableError" not in _crypto_trading_api.__all__
    assert not hasattr(official_order_errors, "CryptoApiPairUnusableError")
    assert not hasattr(_crypto_trading_api, "CryptoApiPairUnusableError")


# The attributes and their types


def test_the_error_names_the_pair_by_crypto_id_not_pair_id():
    error = UnusableCryptoDataError(
        symbol="DOGE", crypto_id=None, field="CryptoAccount.id", reason="is absent"
    )

    assert error.crypto_id is None
    assert not hasattr(error, "pair_id")
    assert list(inspect.signature(UnusableCryptoDataError).parameters) == [
        "symbol",
        "crypto_id",
        "field",
        "reason",
    ]


def test_the_constructor_types_field_and_reason_by_their_aliases():
    hints = typing.get_type_hints(UnusableCryptoDataError.__init__)

    assert hints == {
        "symbol": str,
        "crypto_id": str | None,
        "field": UnusableField,
        "reason": UnusableReason,
        "return": NoneType,
    }
    assert typing.get_origin(UnusableField) is typing.Literal
    assert typing.get_origin(UnusableReason) is typing.Literal


@pytest.mark.parametrize(
    ("alias", "names"),
    [(UnusableField, FIELD_CONSTANTS), (UnusableReason, REASON_CONSTANTS)],
    ids=["field", "reason"],
)
def test_each_alias_holds_exactly_its_constants(alias: object, names: tuple[str, ...]):
    assert typing.get_args(alias) == tuple(getattr(order_errors, name) for name in names)


def names_used(module: ModuleType) -> set[str]:
    """The names ``module``'s code reads, as a bare name or an attribute."""
    tree = ast.parse(inspect.getsource(module))
    return {
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Name | ast.Attribute) and isinstance(node.ctx, ast.Load)
    }


def string_literals(module: ModuleType) -> set[str]:
    tree = ast.parse(inspect.getsource(module))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


@pytest.mark.parametrize("name", [*FIELD_CONSTANTS, *REASON_CONSTANTS])
def test_each_constant_is_raised_somewhere(name: str):
    assert any(name in names_used(module) for module in RAISING_MODULES)


@pytest.mark.parametrize("module", RAISING_MODULES, ids=lambda m: m.__name__)
def test_no_raising_module_writes_a_value_out_instead_of_its_constant(module: ModuleType):
    values = {*typing.get_args(UnusableField), *typing.get_args(UnusableReason)}

    assert string_literals(module).isdisjoint(values)


@pytest.mark.parametrize(
    "value", [*typing.get_args(UnusableField), *typing.get_args(UnusableReason)]
)
def test_the_docstring_lists_every_value_the_error_holds(value: str):
    # The aliases aren't exported, so the docstring is where a caller learns the values.
    doc = " ".join((inspect.getdoc(UnusableCryptoDataError) or "").split())

    assert f'``"{value}"``' in doc
