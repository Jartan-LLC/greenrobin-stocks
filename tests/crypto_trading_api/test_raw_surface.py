"""The raw methods' public surface: the same signature on both clients, the convention, no export.

The whole-surface test (``tests/client/test_surface.py``) checks every public method too; these
name the raw methods so a change to one of them fails here by name.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _crypto_trading_api
from greenrobin_stocks._crypto_trading_api import raw_requests
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

RAW_METHODS = ("get_crypto_api_raw", "post_crypto_api_raw", "sign_crypto_api_request")
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def parameters(method: object) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    signature = inspect.signature(method, eval_str=True)  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]


@pytest.mark.parametrize("name", RAW_METHODS)
def test_each_raw_method_is_a_coroutine_on_async_client_with_the_same_signature(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert parameters(coroutine) == parameters(sync)
    assert (
        inspect.signature(coroutine, eval_str=True).return_annotation
        == inspect.signature(sync, eval_str=True).return_annotation
    )


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", RAW_METHODS)
def test_each_raw_method_follows_the_convention(cls: type[Client] | type[AsyncClient], name: str):
    assert_follows_convention(getattr(cls, name))


def test_the_raw_methods_add_no_export():
    # Their JSON type is written out in each annotation, so the slot exports no alias for it:
    # every name it exports is one of its ``CryptoApi`` classes.
    assert set(greenrobin_stocks.__all__).isdisjoint(RAW_METHODS)
    assert [n for n in _crypto_trading_api.__all__ if not n.startswith("CryptoApi")] == []


def test_the_raw_methods_come_from_the_slots_last_mixin():
    for composed, mixin in (
        (_crypto_trading_api.SyncMethods, raw_requests.SyncMethods),
        (_crypto_trading_api.AsyncMethods, raw_requests.AsyncMethods),
    ):
        assert composed.__bases__[-1] is mixin
        for name in RAW_METHODS:
            assert getattr(composed, name) is vars(mixin)[name]
