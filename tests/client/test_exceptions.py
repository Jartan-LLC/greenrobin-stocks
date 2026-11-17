"""The exception base: exported, and the base of every exception class the package defines.

No test here imports an interim module by name: the module walk imports each module of the
package through ``pkgutil``, and the guard cases run on the clients against the suite mock.
"""

import asyncio
import importlib
import inspect
import pkgutil
import sys
from collections.abc import Iterable
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, GreenrobinStocksError, LoginRequiredError
from greenrobin_stocks._core import ClientState, Routine, requires_login, send
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

URL = f"{API}/sample/"


# AC-001-1, AC-001-4: one exported base, documented as the base of the library's own classes


def test_the_base_is_exported_and_is_an_exception():
    assert "GreenrobinStocksError" in greenrobin_stocks.__all__
    assert greenrobin_stocks.GreenrobinStocksError is GreenrobinStocksError
    assert issubclass(GreenrobinStocksError, Exception)


def test_the_base_docstring_names_the_library_classes_and_excludes_built_ins():
    doc = " ".join((inspect.getdoc(GreenrobinStocksError) or "").split())

    assert "The base of every exception class greenrobin-stocks defines." in doc
    assert "Built-in exceptions the library raises" in doc
    assert "do not derive from it" in doc


# AC-001-2, AC-001-2b: every exception class a package module defines derives from the base


def package_modules() -> list[ModuleType]:
    """Every module of the package, each imported by name."""
    names = [
        info.name
        for info in pkgutil.walk_packages(greenrobin_stocks.__path__, prefix="greenrobin_stocks.")
    ]
    return [greenrobin_stocks, *(importlib.import_module(name) for name in names)]


def exception_classes_not_on_base(modules: Iterable[ModuleType]) -> list[type[BaseException]]:
    """The exception classes the given modules define that don't derive from the base."""
    return [
        value
        for module in modules
        for value in vars(module).values()
        if isinstance(value, type)
        and value.__module__ == module.__name__
        and issubclass(value, BaseException)
        and not issubclass(value, GreenrobinStocksError)
    ]


def assert_on_base(modules: Iterable[ModuleType]) -> None:
    off_base = exception_classes_not_on_base(modules)
    names = [f"{cls.__module__}.{cls.__qualname__}" for cls in off_base]
    assert not names, f"exception classes not deriving from GreenrobinStocksError: {names}"


class SampleOffBaseError(Exception):
    """Defined the way a package module would define an exception, but off the base."""


def test_every_exception_class_of_the_package_derives_from_the_base():
    modules = package_modules()

    assert "greenrobin_stocks._core.client" in {module.__name__ for module in modules}
    assert_on_base(modules)


def test_an_exception_class_off_the_base_is_found_and_named():
    this_module = sys.modules[__name__]

    assert exception_classes_not_on_base([this_module]) == [SampleOffBaseError]
    with pytest.raises(AssertionError, match=r"tests\.client\.test_exceptions\.SampleOffBaseError"):
        assert_on_base([this_module])


# AC-001-3: the clients' guard raises an exception on the base, message and no-send unchanged


def get(state: ClientState, url: str) -> Routine[httpx2.Response]:
    request = state.http.build_request("GET", url, headers=state.headers())
    return (yield from send(request))


class GuardedClient(Client):
    @requires_login
    def guarded(self, url: str) -> int:
        return self._run(get(self._state, url)).status_code


class AsyncGuardedClient(AsyncClient):
    @requires_login
    async def guarded(self, url: str) -> int:
        return (await self._run(get(self._state, url))).status_code


def test_the_sync_guard_raises_on_the_base_and_sends_nothing(http: HttpMock):
    http.get(URL, status=204)

    with pytest.raises(GreenrobinStocksError) as raised:
        GuardedClient().guarded(URL)

    assert type(raised.value) is LoginRequiredError
    assert str(raised.value) == "guarded can only be called when logged in"
    assert http.calls == []


def test_the_async_guard_raises_on_the_base_and_sends_nothing(http: HttpMock):
    http.get(URL, status=204)

    with pytest.raises(GreenrobinStocksError) as raised:
        asyncio.run(AsyncGuardedClient().guarded(URL))

    assert type(raised.value) is LoginRequiredError
    assert str(raised.value) == "guarded can only be called when logged in"
    assert http.calls == []


def test_the_guard_exception_is_exported():
    assert "LoginRequiredError" in greenrobin_stocks.__all__
    assert issubclass(LoginRequiredError, GreenrobinStocksError)
