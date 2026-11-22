"""The orders' public surface: their signatures and exports.

Every assertion is about the order methods, models and exceptions, or a subset check. The
whole-surface test (``tests/client/test_surface.py``) also checks the methods against the
convention and the clients' parity.
"""

import datetime
import importlib
import inspect
from decimal import Decimal

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    CryptoApiKeysRefusedError,
    CryptoApiOrder,
    CryptoApiOrderConfig,
    CryptoApiOrderConnectionFailedError,
    CryptoApiOrderExecution,
    CryptoApiOrderKeysRefusedError,
    CryptoApiOrderRefusedError,
    CryptoApiOrderRetryLaterError,
    CryptoApiOrderSentError,
    CryptoApiOrderTimeoutError,
    CryptoApiOrderUnexpectedResponseError,
    CryptoApiPairUnusableError,
    GreenrobinStocksError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    _crypto_trading_api,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._crypto_trading_api import order_calls
from greenrobin_stocks._models.base import Model
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.crypto_trading_api.orders_support import (
    ORDERS_URL,
    SYMBOL,
    keyed,
    order,
    serve_pair,
)

pytestmark = pytest.mark.unit

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY
EMPTY = inspect.Parameter.empty
NUMBER = Decimal | str | int


def positional(name: str, annotation: object) -> tuple[str, inspect._ParameterKind, object, object]:
    return (name, POSITIONAL, EMPTY, annotation)


def keyword(name: str, default: object) -> tuple[str, inspect._ParameterKind, object, object]:
    return (name, KEYWORD, default, str)


AMOUNT_IN = keyword("amount_in", "quantity")
TIME_IN_FORCE = keyword("time_in_force", "gfd")
CLIENT_ORDER_ID = ("client_order_id", KEYWORD, None, str | None)

# The signatures, as ``METHODS`` in test_reads_surface.py, with each parameter's kind and default.
PLACEMENTS: dict[str, tuple[list[tuple[str, inspect._ParameterKind, object, object]], object]] = {
    "order_crypto_api_market": (
        [
            positional("symbol", str),
            positional("quantity", NUMBER),
            positional("side", str),
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_limit": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("limit_price", NUMBER),
            AMOUNT_IN,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_stop_loss": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("stop_price", NUMBER),
            AMOUNT_IN,
            TIME_IN_FORCE,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_stop_limit": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("limit_price", NUMBER),
            positional("stop_price", NUMBER),
            AMOUNT_IN,
            TIME_IN_FORCE,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
}
TIME_BOUNDS = ("created_at_start", "created_at_end", "updated_at_start", "updated_at_end")
STR_FILTERS = ("symbol", "side", "order_type", "state")
FILTERS = (*TIME_BOUNDS, *STR_FILTERS)
CALLS: dict[str, tuple[list[tuple[str, inspect._ParameterKind, object, object]], object]] = {
    "get_all_crypto_api_orders": (
        [
            *((name, KEYWORD, None, str | datetime.date | None) for name in TIME_BOUNDS),
            *((name, KEYWORD, None, str | None) for name in STR_FILTERS),
        ],
        list[CryptoApiOrder],
    ),
    "get_all_open_crypto_api_orders": ([], list[CryptoApiOrder]),
    "get_crypto_api_order_info": ([positional("order_id", str)], CryptoApiOrder),
    "cancel_crypto_api_order": ([positional("order_id", str)], CryptoApiOrder | None),
    "cancel_all_crypto_api_orders": ([], list[CryptoApiOrder]),
}
METHODS = {**PLACEMENTS, **CALLS}
MODELS = (CryptoApiOrder, CryptoApiOrderConfig, CryptoApiOrderExecution)
# Each post-send subclass and the kind it also is.
SENT_SUBCLASSES: dict[type[CryptoApiOrderSentError], type[Exception]] = {
    CryptoApiOrderRefusedError: RequestRefusedError,
    CryptoApiOrderRetryLaterError: RetryLaterError,
    CryptoApiOrderKeysRefusedError: CryptoApiKeysRefusedError,
    CryptoApiOrderTimeoutError: RequestTimeoutError,
    CryptoApiOrderConnectionFailedError: ConnectionFailedError,
    CryptoApiOrderUnexpectedResponseError: UnexpectedResponseError,
}
EXCEPTIONS = (CryptoApiPairUnusableError, CryptoApiOrderSentError, *SENT_SUBCLASSES)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def parameters(method: object) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    signature = inspect.signature(method, eval_str=True)  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]


# The signatures, on both clients


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_its_documented_signature(cls: type[Client] | type[AsyncClient], name: str):
    expected, returns = METHODS[name]
    method = getattr(cls, name)

    assert parameters(method) == [("self", POSITIONAL, EMPTY, EMPTY), *expected]
    assert inspect.signature(method, eval_str=True).return_annotation == returns


@pytest.mark.parametrize("name", METHODS)
def test_each_async_method_is_a_coroutine_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert parameters(coroutine) == parameters(sync)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type[Client] | type[AsyncClient], name: str):
    assert_follows_convention(getattr(cls, name))


def test_a_client_never_logged_in_places_with_keys(logged_out_client: Client, http: HttpMock):
    serve_pair(http)
    http.post(ORDERS_URL, status=201, json=order())

    placed = keyed(logged_out_client).order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400")

    assert isinstance(placed, CryptoApiOrder)


@pytest.mark.parametrize(
    ("method", "path", "answer"),
    [
        ("get_all_crypto_api_orders", "", {"next": None, "results": []}),
        ("cancel_crypto_api_order", "synthetic-order-1/cancel/", {}),
    ],
)
def test_a_client_never_logged_in_reads_and_cancels_with_keys(
    logged_out_client: Client, http: HttpMock, method: str, path: str, answer: object
):
    http.add("GET" if not path else "POST", ORDERS_URL + path, json=answer)
    arguments = ("synthetic-order-1",) if path else ()

    getattr(keyed(logged_out_client), method)(*arguments)

    assert len(http.calls) == 1


def test_the_slot_composes_the_order_mixins():
    for composed, mixin in (
        (_crypto_trading_api.SyncMethods, order_calls.SyncMethods),
        (_crypto_trading_api.AsyncMethods, order_calls.AsyncMethods),
    ):
        assert issubclass(composed, mixin)
        for name in METHODS:
            assert getattr(composed, name) is vars(mixin)[name]


# The models and exceptions, exported


@pytest.mark.parametrize("cls", [*MODELS, *EXCEPTIONS], ids=lambda c: c.__name__)
def test_each_class_is_exported_from_the_package_through_the_slot(cls: type[object]):
    name = cls.__name__

    assert name in greenrobin_stocks.__all__
    assert name in _crypto_trading_api.__all__
    assert getattr(greenrobin_stocks, name) is cls


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_each_model_is_on_the_model_base(model: type[object]):
    assert issubclass(model, Model)


@pytest.mark.parametrize("error", EXCEPTIONS, ids=lambda e: e.__name__)
def test_each_exception_is_on_the_library_base(error: type[Exception]):
    assert issubclass(error, GreenrobinStocksError)


@pytest.mark.parametrize(("subclass", "kind"), SENT_SUBCLASSES.items(), ids=lambda c: c.__name__)
def test_each_post_send_exception_is_its_kind_and_the_sent_error(
    subclass: type[CryptoApiOrderSentError], kind: type[Exception]
):
    assert issubclass(subclass, kind)
    assert issubclass(subclass, CryptoApiOrderSentError)
    assert CryptoApiOrderSentError.__annotations__ == {"client_order_id": str}


@pytest.mark.parametrize("module", ["order_models", "order_errors", "order_calls"])
def test_no_module_level_name_of_the_orders_is_a_removed_name(module: str):
    full = f"{_crypto_trading_api.__name__}.{module}"
    namespace = vars(importlib.import_module(full))
    defined = {
        name
        for name, value in namespace.items()
        if getattr(value, "__module__", full) == full and not name.startswith("__")
    }

    assert defined
    assert defined.isdisjoint(REMOVED_NAMES)
    names = {*METHODS, *(c.__name__ for c in (*MODELS, *EXCEPTIONS))}
    assert names.isdisjoint(REMOVED_NAMES)


# What each placement's docstring tells a caller

PLACEMENT_STATEMENTS = (
    "POST",
    "once",
    "never rounded",
    "asset_increment",
    "client_order_id",
    "get_all_crypto_api_orders()",
    "before placing the order again",
)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PLACEMENTS)
def test_each_placement_docstring_says_the_requests_rounding_increments_and_recovery(
    cls: type[Client] | type[AsyncClient], name: str
):
    doc = " ".join((inspect.getdoc(getattr(cls, name)) or "").split())

    for statement in PLACEMENT_STATEMENTS:
        assert statement in doc, statement
    assert doc.index("pair") < doc.index("POST")
    if name != "order_crypto_api_market":
        assert "quote_increment" in doc


# What each call's docstring tells a caller

CALL_STATEMENTS: dict[str, tuple[str, ...]] = {
    "get_all_crypto_api_orders": (
        "Every page is read",
        "sent only when given",
        *FILTERS,
        "``type``",
        '``"partially_filled"``',
        '``"stop_loss"``',
    ),
    "get_all_open_crypto_api_orders": (
        "Every page",
        "``canceled``, ``filled`` and ``failed``",
    ),
    "cancel_crypto_api_order": ("once", "``get_crypto_api_order_info`` before cancelling again"),
    "cancel_all_crypto_api_orders": (
        "one at a time",
        "in the order read",
        "sent once and never resent",
        "every open order it can name is tried",
        "``CancelAllError`` names the ids cancelled and the ids that failed",
        "The orders cancelled stay cancelled",
        "``get_all_open_crypto_api_orders`` to see what is left",
    ),
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", CALL_STATEMENTS)
def test_each_call_docstring_says_what_it_reads_and_cancels(
    cls: type[Client] | type[AsyncClient], name: str
):
    doc = inspect.getdoc(getattr(cls, name)) or ""
    joined = " ".join(doc.split())

    for statement in CALL_STATEMENTS[name]:
        assert statement in joined, statement
    assert "Raises:" in doc
