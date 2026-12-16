"""The reads' public surface: their signatures, exports and, for the holdings read, its Raises
names.

Every assertion is about the read methods and models, or a subset check. The whole-surface
test (``tests/client/test_surface.py``) also checks the methods against the convention and
the clients' parity.
"""

import importlib
import inspect
from collections.abc import Iterable
from decimal import Decimal
from typing import Literal

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    CryptoApiHolding,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    CryptoApiTradingPair,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnknownSymbol,
    UnreadableFieldError,
    _crypto_trading_api,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._core.seam import defined_in
from greenrobin_stocks._crypto_trading_api import reads
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._models.base import Model
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

KEYWORD = inspect.Parameter.POSITIONAL_OR_KEYWORD
EMPTY = inspect.Parameter.empty
SYMBOLS = str | Iterable[str]

# The signatures: each parameter after self, and the return annotation.
METHODS: dict[str, tuple[list[tuple[str, object]], object]] = {
    "get_crypto_api_account": ([], CryptoApiAccount),
    "get_crypto_api_trading_pairs": ([], list[CryptoApiTradingPair]),
    "get_crypto_api_trading_pairs_by_symbols": (
        [("input_symbols", SYMBOLS)],
        list[CryptoApiTradingPair | UnknownSymbol],
    ),
    "get_crypto_api_holdings": ([], list[CryptoApiHolding]),
    "get_crypto_api_best_bid_ask": (
        [("input_symbols", SYMBOLS)],
        list[CryptoApiBidAsk | UnknownSymbol],
    ),
    "get_crypto_api_estimated_price": (
        [("symbol", str), ("quantity", Decimal | str | int), ("side", Literal["bid", "ask"])],
        CryptoApiEstimatedPrice,
    ),
}
MODELS = (
    CryptoApiAccount,
    CryptoApiTradingPair,
    CryptoApiHolding,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def parameters(method: object) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    signature = inspect.signature(method, eval_str=True)  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_read_has_its_documented_signature(cls: type[Client] | type[AsyncClient], name: str):
    expected, returns = METHODS[name]
    method = getattr(cls, name)

    assert parameters(method) == [("self", KEYWORD, EMPTY, EMPTY)] + [
        (param, KEYWORD, EMPTY, annotation) for param, annotation in expected
    ]
    assert inspect.signature(method, eval_str=True).return_annotation == returns


@pytest.mark.parametrize("name", METHODS)
def test_each_async_read_is_a_coroutine_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert parameters(coroutine) == parameters(sync)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_read_follows_the_convention(cls: type[Client] | type[AsyncClient], name: str):
    assert_follows_convention(getattr(cls, name))


# The exceptions the holdings read names in its Raises, exactly: the account read's among them.
HOLDINGS_RAISED = {
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    RequestRefusedError,
    UnexpectedResponseError,
    IncompleteResponseError,
    UnreadableFieldError,
    RequestTimeoutError,
    ConnectionFailedError,
}


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_holdings_read_names_exactly_its_exceptions(cls: type[Client] | type[AsyncClient]):
    assert raised(cls.get_crypto_api_holdings) == HOLDINGS_RAISED


def test_a_client_never_logged_in_reads_with_keys(logged_out_client: Client, http: HttpMock):
    http.get(OFFICIAL_HOST + reads.ACCOUNT_PATH, json={"status": "active"})
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    assert logged_out_client.get_crypto_api_account().status == "active"


@pytest.mark.parametrize("model", MODELS, ids=[m.__name__ for m in MODELS])
def test_each_model_is_exported_from_the_package_through_the_slot(model: type[Model]):
    name = model.__name__

    assert name in greenrobin_stocks.__all__
    assert name in _crypto_trading_api.__all__
    assert getattr(greenrobin_stocks, name) is model
    assert issubclass(model, Model)


def test_the_slot_composes_the_read_mixins():
    for composed, mixin in (
        (_crypto_trading_api.SyncMethods, reads.SyncMethods),
        (_crypto_trading_api.AsyncMethods, reads.AsyncMethods),
    ):
        assert issubclass(composed, mixin)
        for name in METHODS:
            assert getattr(composed, name) is vars(mixin)[name]


@pytest.mark.parametrize("module", ["reads", "read_models"])
def test_no_module_level_name_of_the_reads_is_a_removed_name(module: str):
    full = f"{_crypto_trading_api.__name__}.{module}"
    namespace = vars(importlib.import_module(full))
    defined = {
        name
        for name, value in namespace.items()
        if (defined_in(value) if isinstance(value, type) else getattr(value, "__module__", full))
        == full
        and not name.startswith("__")
    }

    assert defined.isdisjoint(REMOVED_NAMES)
    assert {*METHODS, *(m.__name__ for m in MODELS)}.isdisjoint(REMOVED_NAMES)
