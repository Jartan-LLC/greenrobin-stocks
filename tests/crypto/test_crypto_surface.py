"""The crypto reads' public surface: names, parameters, exports and the guard.

The whole-surface test (``tests/client/test_surface.py``) also checks every method and
exported class here against the convention, and the two clients' parity.
"""

import inspect
from collections.abc import Callable
from typing import Any
from unittest import mock

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    MultipleProductAccountsError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownCryptoPairError,
    UnreadableFieldError,
    _crypto,
)
from greenrobin_stocks._core import ClientState, seam as core_seam
from tests.conftest import HttpMock
from tests.crypto.support import DOGE_PAIR_ID, on_client
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

METHODS = (
    "load_crypto_profile",
    "get_crypto_currency_pairs",
    "get_crypto_info",
    "get_crypto_info_by_id",
    "get_crypto_id",
    "get_crypto_quote",
    "get_crypto_quote_by_id",
    "get_crypto_historicals",
    "get_crypto_positions",
    "get_open_crypto_positions",
)
EXPORTS = (
    "CryptoAccount",
    "CryptoCurrencyPair",
    "CryptoCurrency",
    "CryptoQuote",
    "CryptoHistoricalBar",
    "CryptoPosition",
    "UnknownCryptoPairError",
)
ORDER_METHODS = (
    "order_buy_crypto_by_quantity",
    "order_sell_crypto_by_quantity",
    "order_buy_crypto_by_price",
    "order_sell_crypto_by_price",
    "order_buy_crypto_limit",
    "order_sell_crypto_limit",
    "order_buy_crypto_limit_by_price",
    "order_sell_crypto_limit_by_price",
    "order_crypto",
)
ORDER_EXPORTS = (
    "CryptoOrder",
    "CryptoOrderExecution",
    "NoCryptoAccountError",
    "UnusableCryptoDataError",
)
HISTORY_METHODS = (
    "get_all_crypto_orders",
    "get_all_open_crypto_orders",
    "get_crypto_order_info",
    "cancel_crypto_order",
    "cancel_all_crypto_orders",
)
LEADING = {
    "get_crypto_info": "symbol",
    "get_crypto_info_by_id": "crypto_id",
    "get_crypto_id": "symbol",
    "get_crypto_quote": "symbol",
    "get_crypto_quote_by_id": "crypto_id",
    "get_crypto_historicals": "symbol",
}
ACCEPTED = (
    *("minute", "15second", "5minute", "10minute", "hour", "day", "week"),
    *("month", "3month", "year", "5year"),
    *("24_7", "extended", "regular", "trading"),
)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


# Neither client has get_currency_pairs


@pytest.mark.parametrize("cls", CLIENTS)
def test_neither_client_has_get_currency_pairs(cls: type):
    assert not hasattr(cls, "get_currency_pairs")


# Names, parameters and no info


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients(name: str):
    assert callable(getattr(Client, name))
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_takes_its_3_4_16_leading_parameter_and_no_info(cls: type, name: str):
    parameters = list(inspect.signature(getattr(cls, name)).parameters.values())[1:]

    leading = LEADING.get(name)
    if leading is None:
        assert parameters == []
    else:
        assert parameters[0].name == leading
        assert parameters[0].default is inspect.Parameter.empty
    assert "info" not in {p.name for p in parameters}


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_historical_options_are_keyword_only_with_their_defaults(
    cls: type[Client] | type[AsyncClient],
):
    parameters = inspect.signature(cls.get_crypto_historicals).parameters

    options = {name: parameters[name] for name in ("interval", "span", "bounds")}
    assert {name: p.kind for name, p in options.items()} == dict.fromkeys(
        options, inspect.Parameter.KEYWORD_ONLY
    )
    assert {name: p.default for name, p in options.items()} == {
        "interval": "hour",
        "span": "week",
        "bounds": "24_7",
    }


# Exports


def test_the_slot_exports_its_models_and_exceptions():
    assert sorted(_crypto.__all__) == sorted((*EXPORTS, *ORDER_EXPORTS))
    for name in EXPORTS:
        assert name in greenrobin_stocks.__all__
        value = getattr(greenrobin_stocks, name)
        assert isinstance(value, type)
        assert value is getattr(_crypto, name)


def test_the_series_model_is_not_exported():
    assert "CryptoHistoricalSeries" not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, "CryptoHistoricalSeries")


# The Raises entries each read has beyond the ones every read has.
EVERY_READ_RAISES = {LoginRequiredError, RequestFailedError, UnreadableFieldError}
RAISED: dict[str, set[type[BaseException]]] = {
    "load_crypto_profile": {UnexpectedResponseError, MultipleProductAccountsError},
    "get_crypto_currency_pairs": {UnexpectedResponseError},
    "get_crypto_info": {TypeError, ValueError, UnknownCryptoPairError, UnexpectedResponseError},
    "get_crypto_info_by_id": {
        *(TypeError, ValueError, UnknownCryptoPairError, UnexpectedResponseError),
    },
    "get_crypto_id": {
        *(TypeError, ValueError, UnknownCryptoPairError),
        *(IncompleteResponseError, UnexpectedResponseError),
    },
    "get_crypto_quote": {
        *(TypeError, ValueError, UnknownCryptoPairError),
        *(IncompleteResponseError, UnexpectedResponseError),
    },
    "get_crypto_quote_by_id": {TypeError, ValueError},
    "get_crypto_historicals": {
        *(TypeError, ValueError, UnknownCryptoPairError),
        *(IncompleteResponseError, UnexpectedResponseError),
    },
    "get_crypto_positions": {UnexpectedResponseError, MultipleProductAccountsError},
    "get_open_crypto_positions": {UnexpectedResponseError, MultipleProductAccountsError},
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_documents_what_it_raises(cls: type, name: str):
    assert raised(getattr(cls, name)) == EVERY_READ_RAISES | RAISED[name]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_historicals_docstring_lists_every_accepted_value(
    cls: type[Client] | type[AsyncClient],
):
    doc = inspect.getdoc(cls.get_crypto_historicals) or ""

    for value in ACCEPTED:
        assert f"``{value}``" in doc


@pytest.mark.parametrize("name", EXPORTS)
def test_each_exported_class_has_a_docstring(name: str):
    assert inspect.getdoc(getattr(greenrobin_stocks, name))


# The guard: every method refuses a client not logged in, before any request

CALLS: list[Any] = [
    pytest.param(on_client(lambda c: c.load_crypto_profile()), id="load_crypto_profile"),
    pytest.param(
        on_client(lambda c: c.get_crypto_currency_pairs()), id="get_crypto_currency_pairs"
    ),
    pytest.param(on_client(lambda c: c.get_crypto_info("DOGE")), id="get_crypto_info"),
    pytest.param(
        on_client(lambda c: c.get_crypto_info_by_id(DOGE_PAIR_ID)), id="get_crypto_info_by_id"
    ),
    pytest.param(on_client(lambda c: c.get_crypto_id("DOGE")), id="get_crypto_id"),
    pytest.param(on_client(lambda c: c.get_crypto_quote("DOGE")), id="get_crypto_quote"),
    pytest.param(
        on_client(lambda c: c.get_crypto_quote_by_id(DOGE_PAIR_ID)), id="get_crypto_quote_by_id"
    ),
    pytest.param(
        on_client(lambda c: c.get_crypto_historicals("DOGE")), id="get_crypto_historicals"
    ),
    pytest.param(on_client(lambda c: c.get_crypto_positions()), id="get_crypto_positions"),
    pytest.param(
        on_client(lambda c: c.get_open_crypto_positions()), id="get_open_crypto_positions"
    ),
]


def test_the_guard_covers_every_method():
    assert [param.id for param in CALLS] == list(METHODS)


@pytest.mark.parametrize("call", CALLS)
def test_each_method_needs_a_logged_in_client(
    logged_out_client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises(
        LoginRequiredError, match=r"needs a logged-in client: call login\(\) first$"
    ):
        call(logged_out_client)

    assert http.calls == []


# The slot's shape


@pytest.mark.parametrize("mixin", [_crypto.SyncMethods, _crypto.AsyncMethods])
def test_each_mixin_holds_the_crypto_methods_and_nothing_else(mixin: type):
    assert core_seam._members(mixin) == {*METHODS, *ORDER_METHODS, *HISTORY_METHODS}


def test_the_slot_adds_no_client_doc():
    assert _crypto.CLIENT_DOC == ""


def test_the_slot_sets_up_no_client_state():
    state = mock.create_autospec(ClientState, instance=True)

    _crypto.construct(state)

    assert state.mock_calls == []


# The unknown-pair exception


def test_the_exception_for_a_symbol():
    error = UnknownCryptoPairError(symbol=" doge ")

    assert isinstance(error, GreenrobinStocksError)
    assert (error.symbol, error.crypto_id) == (" doge ", None)
    assert error.args == ("no crypto pair has asset code ' doge '",)


def test_the_exception_for_an_id():
    error = UnknownCryptoPairError(crypto_id=DOGE_PAIR_ID)

    assert (error.symbol, error.crypto_id) == (None, DOGE_PAIR_ID)
    assert error.args == (f"no crypto pair has id {DOGE_PAIR_ID!r}",)


@pytest.mark.parametrize(
    "arguments", [{}, {"symbol": "DOGE", "crypto_id": DOGE_PAIR_ID}], ids=["neither", "both"]
)
def test_the_exception_takes_exactly_one_value(arguments: dict[str, Any]):
    with pytest.raises(TypeError, match=r"^give exactly one of symbol and crypto_id$"):
        UnknownCryptoPairError(**arguments)


def test_the_exception_offers_only_symbol_and_crypto_id():
    parameters = inspect.signature(UnknownCryptoPairError).parameters

    public = [name for name in parameters if not name.startswith("_")]

    assert public == ["symbol", "crypto_id"]
    assert {parameters[name].kind for name in public} == {inspect.Parameter.KEYWORD_ONLY}
    with pytest.raises(TypeError, match=r"unexpected keyword argument 'noun'"):
        UnknownCryptoPairError(symbol="DOGE-USD", noun="symbol")  # pyright: ignore[reportCallIssue]


def test_the_exception_derives_from_the_base_only():
    assert UnknownCryptoPairError.__bases__ == (GreenrobinStocksError,)
