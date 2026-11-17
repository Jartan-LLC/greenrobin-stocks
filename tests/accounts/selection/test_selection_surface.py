"""The selection's public surface: exports, signatures, docstrings, the reference page and the login guard."""

import importlib.util
import inspect
import re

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
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)
METHODS = ("get_all_accounts", "load_account_profile", "load_portfolio_profile")
EXPORTS = [
    "Account",
    "AccountCashBalance",
    "AccountMarginBalance",
    "Portfolio",
    "DefaultAccountError",
]
LISTING_RULE = (
    "The list holds every account Robinhood lists, of every type, in Robinhood's order and "
    "unfiltered"
)
TYPES_RULE = "brokerage_account_type tells the types apart."
DEFAULT_RULE = {
    "load_account_profile": (
        "With no account_number, the call returns the account Robinhood marks as the default, "
        "wherever it is listed, and raises DefaultAccountError when none or several are "
        "marked. With one, it returns that account."
    ),
    "load_portfolio_profile": (
        "With no account_number, the call returns the portfolio of the account Robinhood "
        "marks as the default, wherever it is listed, and raises DefaultAccountError when none "
        "or several are marked. With one, it returns that account's portfolio."
    ),
}


# AC-002-2e and the exports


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


# AC-001-6, AC-002-4, AC-003-4: convention and signatures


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


# SD-3: a logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)()

    assert http.calls == []


# AC-001-7, AC-002-2e, AC-002-7, AC-003-5: the reference page


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("selection"), "greenrobin_stocks"))


def method_text(section: str, name: str) -> str:
    """The part of a client's section documenting ``name``, up to the next method."""
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}
    begin = starts[name]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    return words(section[begin:end])


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_page_documents_the_exception_and_the_models(page: dict[str, str]):
    for name in EXPORTS:
        assert f"greenrobin_stocks.{name}" in page, name
    assert "never which" in words(page["greenrobin_stocks.DefaultAccountError"])


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_page_states_each_methods_rule_under_both_clients(page: dict[str, str], client: str):
    section = page[f"greenrobin_stocks.{client}"]

    listing = method_text(section, "get_all_accounts")
    assert words(LISTING_RULE) in listing
    assert words(TYPES_RULE) in listing
    for name, rule in DEFAULT_RULE.items():
        assert words(rule) in method_text(section, name), name


def test_the_rule_sentences_are_the_docstrings():
    for name, rule in {"get_all_accounts": LISTING_RULE, **DEFAULT_RULE}.items():
        assert words(rule) in words(inspect.getdoc(getattr(Client, name)) or ""), name
