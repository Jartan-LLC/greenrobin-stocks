"""The history's surface: sub-package root, imports, exports, signature, docs and a removal."""

import dataclasses
import importlib.util
import inspect
import re
import typing
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    PortfolioHistoricalAmount,
    PortfolioHistoricalPoint,
    PortfolioHistoricalSeries,
    PortfolioHistoricalSpan,
    PortfolioHistoricalSpanSet,
)
from greenrobin_stocks._accounts import AsyncMethods as SlotAsyncMethods
from greenrobin_stocks._accounts import SyncMethods as SlotSyncMethods
from greenrobin_stocks._accounts import _history
from greenrobin_stocks._core import AsyncCore, SyncCore
from tests.accounts.reference_support import method_text
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import words
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

EXPORTS = [
    "PortfolioHistoricalSeries",
    "PortfolioHistoricalPoint",
    "PortfolioHistoricalAmount",
    "PortfolioHistoricalSpanSet",
    "PortfolioHistoricalSpan",
]
MODELS = [
    PortfolioHistoricalSeries,
    PortfolioHistoricalPoint,
    PortfolioHistoricalAmount,
    PortfolioHistoricalSpanSet,
    PortfolioHistoricalSpan,
]
SPANS = ("day", "week", "month", "3month", "ytd", "year", "all")
# The names arguments.py, routine.py and the models module define, none of which the root binds.
INNER_NAMES = (
    "Span",
    "SPANS",
    "check_history_arguments",
    "PERFORMANCE_URL",
    "CHART_QUERY",
    "portfolio_history",
    "read_epoch_seconds",
    "series_from_answer",
)
RAISES = {
    "ValueError",
    "TypeError",
    "DefaultAccountError",
    "RequestFailedError",
    "UnexpectedResponseError",
    "UnreadableFieldError",
    "LoginRequiredError",
}
ALLOWED_IMPORTS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._accounts._selection",
    "greenrobin_stocks._accounts._history",
)


# The sub-package root


def test_the_root_binds_the_mixins_the_exports_and_an_empty_client_doc():
    assert _history.__all__ == EXPORTS
    assert _history.CLIENT_DOC == ""
    assert not hasattr(_history, "construct")
    assert _history.SyncMethods.__bases__ == (SyncCore,)
    assert _history.AsyncMethods.__bases__ == (AsyncCore,)
    assert _history.SyncMethods in SlotSyncMethods.__mro__
    assert _history.AsyncMethods in SlotAsyncMethods.__mro__


def test_the_root_binds_no_name_of_the_inner_modules():
    assert set(INNER_NAMES).isdisjoint(vars(_history))


def test_the_modules_import_only_the_core_the_request_path_the_model_base_and_the_selection():
    files = sorted(Path(_history.__file__).parent.glob("*.py"))
    assert len(files) > 1
    for path in files:
        for name in imported(path):
            if within(name, "greenrobin_stocks"):
                assert any(within(name, allowed) for allowed in ALLOWED_IMPORTS), (path.name, name)


# The exports


def test_the_models_are_exported_adjacent_in_order():
    names = greenrobin_stocks.__all__
    start = names.index("PortfolioHistoricalSeries")

    assert names[start : start + len(EXPORTS)] == EXPORTS
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_history, name), name


# The convention and the signature


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_method_follows_the_convention(cls: type[Client | AsyncClient]):
    assert_follows_convention(cls.get_historical_portfolio)


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_signature_is_keyword_only_with_its_defaults_and_literals(
    cls: type[Client | AsyncClient],
):
    signature = inspect.signature(cls.get_historical_portfolio, eval_str=True)
    parameters = signature.parameters

    assert list(parameters) == ["self", "span", "account_number"]
    for name in ("span", "account_number"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY, name
    assert [parameters[name].default for name in list(parameters)[1:]] == ["week", None]
    assert signature.return_annotation is PortfolioHistoricalSeries
    assert typing.get_args(parameters["span"].annotation) == SPANS


def test_the_twins_share_one_signature_and_are_sync_and_coroutine():
    sync, coroutine = Client.get_historical_portfolio, AsyncClient.get_historical_portfolio

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)


def test_a_positional_argument_raises_type_error(client: Client):
    with pytest.raises(TypeError):
        client.get_historical_portfolio("day")  # pyright: ignore[reportCallIssue]


# Docstrings


def test_the_docstring_is_complete_and_lists_every_value():
    doc = Client.get_historical_portfolio.__doc__

    assert doc
    assert "{" not in doc
    for value in SPANS:
        assert f"``{value}``" in doc, value


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_docstring_names_the_exceptions_it_raises(cls: type[Client | AsyncClient]):
    assert {exception.__name__ for exception in raised(cls.get_historical_portfolio)} == RAISES


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_docstring_has_an_args_entry_per_parameter(cls: type[Client | AsyncClient]):
    assert list(entries(cls.get_historical_portfolio, "Args")) == ["span", "account_number"]


@pytest.mark.parametrize("model", MODELS)
def test_each_model_docstring_has_an_attribute_entry_per_field(model: type):
    doc = inspect.getdoc(model) or ""
    attributes = doc.split("Attributes:", 1)[1]

    for field in dataclasses.fields(model):
        assert re.search(rf"^    {field.name}: ", attributes, re.MULTILINE), field.name
    assert ".raw" in doc
    assert "None" in doc


# The reference page

SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
@pytest.mark.parametrize("model", MODELS)
def test_the_page_documents_each_model_and_its_fields(reference_page: dict[str, str], model: type):
    section = words(reference_page[f"greenrobin_stocks.{model.__name__}"])

    assert words((inspect.getdoc(model) or "").splitlines()[0]) in section
    for field in dataclasses.fields(model):
        assert field.name in section, field.name


@SPHINX
@pytest.mark.parametrize("client_name", ["Client", "AsyncClient"])
def test_the_page_states_the_values_and_the_raises(
    reference_page: dict[str, str], client_name: str
):
    text = method_text(
        reference_page[f"greenrobin_stocks.{client_name}"], "get_historical_portfolio"
    )

    assert "DefaultAccountError" in text
    assert "ValueError" in text
    for value in SPANS:
        assert re.search(rf"(?<![\w]){re.escape(value)}(?![\w])", text), value


# load_phoenix_account is on neither client


def test_neither_client_class_nor_instance_has_load_phoenix_account(
    client: Client, harness_run: HarnessRun
):
    assert not hasattr(Client, "load_phoenix_account")
    assert not hasattr(AsyncClient, "load_phoenix_account")
    assert not hasattr(harness_run.client, "load_phoenix_account")
    assert not hasattr(client, "load_phoenix_account")


def test_calling_load_phoenix_account_raises_attribute_error(client: Client):
    with pytest.raises(AttributeError):
        client.load_phoenix_account()  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
