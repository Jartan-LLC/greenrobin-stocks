"""The slot's public surface: its methods and exports.

Every assertion is about the key methods and the exports, or a subset check. The
whole-surface test (``tests/client/test_surface.py``) also checks the methods against the
convention, and the two clients' parity.
"""

import importlib
import inspect
import os
import pkgutil

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    GreenrobinStocksError,
    RequestRefusedError,
    _crypto_trading_api,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._core.seam import defined_in
from tests.convention import assert_follows_convention
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY, held
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

METHODS = ("set_crypto_api_keys", "save_crypto_api_keys", "load_crypto_api_keys")
EXPORTS = {
    "CryptoApiKeysMissingError": GreenrobinStocksError,
    "CryptoApiKeysRefusedError": RequestRefusedError,
}
# Package-private, for the reads and orders.
ROUTINES = {
    "signed": ("signed_request", "signed_pages"),
    "routes": ("OFFICIAL_HOST", "checked_path", "checked_url"),
}
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
PATH = str | os.PathLike[str] | None


def own_modules() -> list[str]:
    path = _crypto_trading_api.__path__
    return [_crypto_trading_api.__name__] + [
        f"{_crypto_trading_api.__name__}.{info.name}" for info in pkgutil.iter_modules(path)
    ]


def parameters(method: object) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    signature = inspect.signature(method, eval_str=True)  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]


# The key methods on both clients


def test_set_takes_the_two_keys_by_position_or_keyword():
    keyword = inspect.Parameter.POSITIONAL_OR_KEYWORD
    empty = inspect.Parameter.empty

    assert parameters(Client.set_crypto_api_keys) == [
        ("self", keyword, empty, empty),
        ("api_key", keyword, empty, str),
        ("private_key", keyword, empty, str),
    ]


@pytest.mark.parametrize("name", ["save_crypto_api_keys", "load_crypto_api_keys"])
def test_save_and_load_take_a_keyword_only_path(name: str):
    assert parameters(getattr(Client, name)) == [
        (
            "self",
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.empty,
            inspect.Parameter.empty,
        ),
        ("path", inspect.Parameter.KEYWORD_ONLY, None, PATH),
    ]


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_a_coroutine_on_async_client_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert parameters(coroutine) == parameters(sync)
    for method in (sync, coroutine):
        assert inspect.signature(method, eval_str=True).return_annotation is None


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type[Client] | type[AsyncClient], name: str):
    assert_follows_convention(getattr(cls, name))


@pytest.mark.parametrize("cls", CLIENTS)
def test_save_and_load_warn_to_keep_the_key_file_private(cls: type[Client] | type[AsyncClient]):
    save = " ".join((inspect.getdoc(cls.save_crypto_api_keys) or "").split())
    load = " ".join((inspect.getdoc(cls.load_crypto_api_keys) or "").split())

    assert (
        "The file holds both keys, so keep it as private as the session file: never commit it "
        "or share it." in save
    )
    assert (
        "Where the platform has POSIX modes, a file group or others can read, or one you don't "
        "own, logs a WARNING naming it and advising ``chmod 600``, and still loads: keep it "
        "``0600``, as ``save_crypto_api_keys`` leaves it." in load
    )


def test_a_client_never_logged_in_calls_each_method(
    logged_out_client: Client, harness_run: HarnessRun
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    logged_out_client.save_crypto_api_keys()
    logged_out_client.load_crypto_api_keys()

    assert held(harness_run.client) is not None
    assert not harness_run.client._state.logged_in


# Exports and their bases


@pytest.mark.parametrize("name", EXPORTS)
def test_each_own_exception_is_exported_from_the_package_through_the_slot(name: str):
    assert name in greenrobin_stocks.__all__
    assert name in _crypto_trading_api.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_crypto_trading_api, name)
    assert issubclass(getattr(greenrobin_stocks, name), EXPORTS[name])


def test_the_missing_error_derives_from_the_library_base_only():
    assert CryptoApiKeysMissingError.__bases__ == (GreenrobinStocksError,)


def test_the_refused_error_is_a_refused_request():
    assert CryptoApiKeysRefusedError.__bases__ == (RequestRefusedError,)


def test_the_refused_error_takes_a_detail_in_place_of_its_own():
    error = CryptoApiKeysRefusedError(
        method="get", url="https://trading.robinhood.com/api/", status=401, detail="synthetic"
    )

    assert str(error) == (
        "Robinhood refused the API key or the signature: GET https://trading.robinhood.com/api/, "
        "status 401: synthetic"
    )


def test_the_official_api_routines_are_in_no_all():
    routes = importlib.import_module(f"{_crypto_trading_api.__name__}.routes")

    assert routes.OFFICIAL_HOST == "https://trading.robinhood.com"
    for module_name, names in ROUTINES.items():
        module = importlib.import_module(f"{_crypto_trading_api.__name__}.{module_name}")
        for name in names:
            assert hasattr(module, name)
            assert name not in greenrobin_stocks.__all__
            assert name not in _crypto_trading_api.__all__
            assert name not in getattr(module, "__all__", ())


# No 3.4.16 inventory name at module level under the slot


@pytest.mark.parametrize("module", own_modules())
def test_no_module_level_name_under_the_slot_is_a_removed_name(module: str):
    namespace = vars(importlib.import_module(module))
    defined = {
        name
        for name, value in namespace.items()
        if (defined_in(value) if isinstance(value, type) else getattr(value, "__module__", module))
        == module
        and not name.startswith("__")
    }

    assert defined.isdisjoint(REMOVED_NAMES)
    assert {*METHODS, *EXPORTS, *ROUTINES}.isdisjoint(REMOVED_NAMES)
