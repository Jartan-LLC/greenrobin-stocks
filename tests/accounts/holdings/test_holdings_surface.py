"""The holdings' surface: sub-package, export, imports, signatures, docs and login guard.

Each test asserts this sub-package's own names only: other sub-packages add their own beside them.
"""

import dataclasses
import importlib.util
import inspect
import re
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
import greenrobin_stocks._accounts as accounts_slot
from greenrobin_stocks import AsyncClient, Client, LoginRequiredError, StockHolding
from greenrobin_stocks._accounts import _holdings
from greenrobin_stocks._accounts._holdings import routines
from greenrobin_stocks._accounts._holdings.models import ABSENT_VALUES
from greenrobin_stocks._core import AsyncCore, SyncCore, seam as core_seam
from greenrobin_stocks._market_data._company.fundamentals import FUNDAMENTALS_BATCH
from greenrobin_stocks._market_data._lookups.instruments import INSTRUMENTS_BATCH
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from greenrobin_stocks._models.base import Model
from tests.accounts.reference_support import method_text
from tests.client.imports_support import imported, within
from tests.client.reference_page_support import words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

HOLDINGS_DIR = Path(_holdings.__file__).parent
HOLDINGS = "greenrobin_stocks._accounts._holdings"
# The only package modules ``_holdings`` may import, besides its own.
ALLOWED = frozenset(
    {
        "greenrobin_stocks._core",
        "greenrobin_stocks._inputs.flag_input",
        "greenrobin_stocks._models.base",
        "greenrobin_stocks._accounts._selection",
        "greenrobin_stocks._accounts._records",
        "greenrobin_stocks._market_data",
        "greenrobin_stocks._market_data._company",
    }
)
METHODS = ("build_holdings", "build_all_holdings")


# The sub-package's shape


def test_the_mixins_derive_from_the_core_bases_and_carry_the_two_methods():
    assert issubclass(_holdings.SyncMethods, SyncCore)
    assert issubclass(_holdings.AsyncMethods, AsyncCore)
    assert set(METHODS) <= core_seam._members(_holdings.SyncMethods)
    assert set(METHODS) <= core_seam._members(_holdings.AsyncMethods)


def test_the_sub_package_exports_stock_holding_and_has_no_hook():
    assert _holdings.__all__ == ["StockHolding"]
    assert _holdings.CLIENT_DOC == ""
    assert not hasattr(_holdings, "construct")
    assert _holdings.__doc__


def test_the_slot_root_binds_no_other_name_of_holdings():
    from_holdings = [
        name
        for name, value in vars(accounts_slot).items()
        if (
            core_seam.defined_in(value)
            if isinstance(value, type)
            else getattr(value, "__module__", "")
        ).startswith(f"{HOLDINGS}.")
    ]

    assert from_holdings == ["StockHolding"]


# The export


def test_stock_holding_is_exported_from_the_package():
    assert "StockHolding" in greenrobin_stocks.__all__
    assert greenrobin_stocks.StockHolding is _holdings.StockHolding
    assert issubclass(StockHolding, Model)


def test_the_old_name_holding_is_gone_from_the_package():
    assert "Holding" not in greenrobin_stocks.__all__
    assert "Holding" not in _holdings.__all__
    assert not hasattr(_holdings, "Holding")
    assert not hasattr(accounts_slot, "Holding")


# Imports


def holdings_modules() -> list[Path]:
    return sorted(HOLDINGS_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", holdings_modules(), ids=lambda p: p.name)
def test_each_module_imports_only_the_stdlib_its_own_modules_and_the_consumed_ones(path: Path):
    names = list(imported(path))

    refused = [
        name
        for name in names
        if not (
            name.split(".", maxsplit=1)[0] in sys.stdlib_module_names
            and not within(name, "greenrobin_stocks")
        )
        and name not in ALLOWED
        and not within(name, HOLDINGS)
    ]
    assert refused == []


def test_the_import_rule_refuses_the_slot_root_request_path_and_lookups():
    for name in (
        "greenrobin_stocks",
        "greenrobin_stocks._accounts",
        "greenrobin_stocks._request",
        "greenrobin_stocks._accounts._history",
        "greenrobin_stocks._market_data._lookups",
        "greenrobin_stocks.account",
    ):
        assert name not in ALLOWED
        assert not within(name, HOLDINGS)


# Convention and signatures


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type, name: str):
    assert_follows_convention(getattr(cls, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert "info" not in inspect.signature(sync).parameters


def test_build_holdings_takes_two_keyword_only_options():
    signature = inspect.signature(Client.build_holdings)
    parameters = signature.parameters

    assert list(parameters) == ["self", "account_number", "with_dividends"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None
    assert parameters["with_dividends"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["with_dividends"].default is False
    assert signature.return_annotation == dict[str, StockHolding]


def test_build_all_holdings_takes_no_account_number():
    signature = inspect.signature(Client.build_all_holdings)
    parameters = signature.parameters

    assert list(parameters) == ["self", "with_dividends"]
    assert parameters["with_dividends"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["with_dividends"].default is False
    assert signature.return_annotation == list[StockHolding]


# The Raises sections

READ = {
    "LoginRequiredError",
    "RequestFailedError",
    "UnreadableFieldError",
    "UnexpectedResponseError",
}
RAISES: dict[str, set[str]] = {
    "build_holdings": {*READ, "TypeError", "ValueError", "DefaultAccountError"},
    "build_all_holdings": {*READ, "TypeError"},
}


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    assert {exception.__name__ for exception in raised(getattr(cls, name))} == RAISES[name]


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_type_error_entry_names_a_with_dividends_that_isnt_a_bool(cls: type, name: str):
    refusal = "``with_dividends`` isn't a ``bool`` (``0`` and ``1`` included)"

    assert refusal in entries(getattr(cls, name))["TypeError"]


# The cases of a record of another account, and of an unreadable dividend
CASES = {
    "build_holdings": (
        "or a position or the portfolio is of another account, or names none; or, with "
        "``with_dividends=True``, a dividend is of another account, or names none.",
        "or, with ``with_dividends=True``, a paid or reinvested dividend has no amount",
        "a dividend isn't a JSON object or its ``account`` isn't text",
    ),
    "build_all_holdings": (
        "or a position or a portfolio read for one account is of another, or names none; or, "
        "with ``with_dividends=True``, a dividend read for one account is of another, or names "
        "none.",
        "or, with ``with_dividends=True``, a paid or reinvested dividend has no amount",
        "a dividend isn't a JSON object or its ``account`` isn't text",
    ),
}


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_another_accounts_records_and_unreadable_dividends(
    cls: type, name: str
):
    doc = words(inspect.getdoc(getattr(cls, name)) or "")

    for case in CASES[name]:
        assert words(case) in doc, case


# A logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)()

    assert http.calls == []


# The docstrings and the reference page


@pytest.mark.parametrize(
    "owner",
    [StockHolding, *(getattr(cls, name) for cls in (Client, AsyncClient) for name in METHODS)],
    ids=lambda owner: owner.__qualname__,
)
def test_the_absent_values_rule_is_written_into_each_docstring(owner: object):
    doc = inspect.getdoc(owner) or ""

    assert "{absent_values}" not in doc
    assert words(ABSENT_VALUES) in words(doc)


def test_the_batch_sizes_are_named_by_the_market_data_lookups_constants():
    doc = words(routines.__doc__ or "")
    sizes = {
        "INSTRUMENTS_BATCH": INSTRUMENTS_BATCH,
        "QUOTES_BATCH": QUOTES_BATCH,
        "FUNDAMENTALS_BATCH": FUNDAMENTALS_BATCH,
    }

    assert [name for name in sizes if name not in doc] == []
    assert [size for size in sizes.values() if re.search(rf"\b{size}\b", doc)] == []


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_page_documents_stock_holding_and_its_fields(reference_page: dict[str, str]):
    section = reference_page["greenrobin_stocks.StockHolding"]
    model: type = StockHolding

    for field in dataclasses.fields(model):
        assert re.search(rf"^ +{field.name}$", section, re.MULTILINE), field.name


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_page_shows_the_absent_values_rule_under_both_clients(
    reference_page: dict[str, str], client: str
):
    section = reference_page[f"greenrobin_stocks.{client}"]

    for name in METHODS:
        assert words(ABSENT_VALUES) in method_text(section, name), name
