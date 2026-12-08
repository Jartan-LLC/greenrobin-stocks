"""The selection's public surface: exports, signatures, the reference page and the login guard."""

import importlib.util
import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    DefaultAccountError,
    GreenrobinStocksError,
    LoginRequiredError,
)
from greenrobin_stocks._accounts import _selection
from tests.client.test_reference_page import words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

METHODS = ("get_all_accounts", "load_account_profile", "load_portfolio_profile")
EXPORTS = [
    "Account",
    "AccountCashBalance",
    "AccountMarginBalance",
    "Portfolio",
    "DefaultAccountError",
]

# The exports, and the exception's base


def test_the_classes_are_exported_in_order_after_the_earlier_slots():
    names = greenrobin_stocks.__all__
    start = names.index("Account")

    assert names[start : start + len(EXPORTS)] == EXPORTS
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_selection, name)
    earlier = [
        name
        for slot in (greenrobin_stocks._request, greenrobin_stocks._models)
        for name in slot.__all__
    ]
    assert set(earlier) <= set(names[:start])


def test_the_exception_derives_from_the_library_base():
    assert issubclass(DefaultAccountError, GreenrobinStocksError)
    assert DefaultAccountError.__mro__[1] is GreenrobinStocksError


# Convention and signatures


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type, name: str):
    assert_follows_convention(getattr(cls, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_and_one_docstring_on_both_clients(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert sync.__doc__
    assert sync.__doc__ == coroutine.__doc__
    assert {"info", "data_type"}.isdisjoint(inspect.signature(sync).parameters)


def test_the_listing_takes_no_argument():
    assert list(inspect.signature(Client.get_all_accounts).parameters) == ["self"]


@pytest.mark.parametrize("name", ["load_account_profile", "load_portfolio_profile"])
def test_the_account_number_is_keyword_only_and_defaults_to_none(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert list(parameters) == ["self", "account_number"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None


# The Raises sections

READ = {"LoginRequiredError", "RequestFailedError", "UnreadableFieldError"}
RAISES: dict[str, set[str]] = {
    "get_all_accounts": {*READ, "UnexpectedResponseError"},
    **{
        name: {*READ, "TypeError", "ValueError", "DefaultAccountError", "RequestRefusedError"}
        for name in ("load_account_profile", "load_portfolio_profile")
    },
}


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    assert {exception.__name__ for exception in raised(getattr(cls, name))} == RAISES[name]


# A logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)()

    assert http.calls == []


# The reference page


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_page_documents_the_exception_and_the_models(reference_page: dict[str, str]):
    for name in EXPORTS:
        assert f"greenrobin_stocks.{name}" in reference_page, name
    assert "never which" in words(reference_page["greenrobin_stocks.DefaultAccountError"])
