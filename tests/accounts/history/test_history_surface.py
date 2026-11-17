"""The portfolio history's surface: the sub-package root, imports, exports, signature, docs and ST-002's removal."""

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
    PortfolioHistoricalBar,
    PortfolioHistoricalSeries,
)
from greenrobin_stocks._accounts import AsyncMethods as SlotAsyncMethods
from greenrobin_stocks._accounts import SyncMethods as SlotSyncMethods
from greenrobin_stocks._accounts import _history
from greenrobin_stocks._core import AsyncCore, SyncCore
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.convention import assert_follows_convention
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

EXPORTS = ["PortfolioHistoricalSeries", "PortfolioHistoricalBar"]
INTERVALS = ("5minute", "10minute", "hour", "day", "week")
SPANS = ("day", "week", "month", "3month", "year", "5year", "all")
BOUNDS = ("regular", "extended", "trading")
# The names arguments.py and routine.py define, none of which the root binds.
INNER_NAMES = (
    "Interval",
    "Span",
    "Bounds",
    "INTERVALS",
    "SPANS",
    "BOUNDS",
    "DAY_ONLY_BOUNDS",
    "check_history_arguments",
    "HISTORICALS_URL",
    "portfolio_history",
)
ALLOWED_IMPORTS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._accounts._selection",
    "greenrobin_stocks._accounts._history",
)
DEFAULT_RULE = (
    "With no account_number, the call returns the history of the account Robinhood marks as "
    "the default, wherever it is listed, and raises DefaultAccountError when none or several "
    "are marked. With one, it returns that account's history, with no listing read."
)
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)


# The sub-package root (HD-1)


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


# AC-001-7: the exports


def test_the_models_are_exported_adjacent_in_order():
    names = greenrobin_stocks.__all__
    start = names.index("PortfolioHistoricalSeries")

    assert names[start : start + 2] == EXPORTS
    assert greenrobin_stocks.PortfolioHistoricalSeries is _history.PortfolioHistoricalSeries
    assert greenrobin_stocks.PortfolioHistoricalBar is _history.PortfolioHistoricalBar


# AC-001-6: the convention and the signature


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_method_follows_the_convention(cls: type[Client | AsyncClient]):
    assert_follows_convention(cls.get_historical_portfolio)


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_signature_is_keyword_only_with_its_defaults_and_literals(
    cls: type[Client | AsyncClient],
):
    signature = inspect.signature(cls.get_historical_portfolio, eval_str=True)
    parameters = signature.parameters

    assert list(parameters) == ["self", "interval", "span", "bounds", "account_number"]
    for name in ("interval", "span", "bounds", "account_number"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY, name
    assert [parameters[name].default for name in list(parameters)[1:]] == [
        "hour",
        "week",
        "regular",
        None,
    ]
    assert "info" not in parameters
    assert signature.return_annotation is PortfolioHistoricalSeries
    assert typing.get_args(parameters["interval"].annotation) == INTERVALS
    assert typing.get_args(parameters["span"].annotation) == SPANS
    assert typing.get_args(parameters["bounds"].annotation) == BOUNDS


def test_the_twins_share_one_signature_and_are_sync_and_coroutine():
    sync, coroutine = Client.get_historical_portfolio, AsyncClient.get_historical_portfolio

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)


def test_a_positional_argument_raises_type_error(client: Client):
    with pytest.raises(TypeError):
        client.get_historical_portfolio("day")  # pyright: ignore[reportCallIssue]


# Docstrings


def test_the_twins_docstrings_are_equal_complete_and_list_every_value():
    doc = Client.get_historical_portfolio.__doc__

    assert doc
    assert doc == AsyncClient.get_historical_portfolio.__doc__
    assert "{" not in doc
    for value in (*INTERVALS, *SPANS, *BOUNDS):
        assert f"``{value}``" in doc, value
    assert words(DEFAULT_RULE) in words(doc)
    assert 'span="day"' in doc


@pytest.mark.parametrize("model", [PortfolioHistoricalSeries, PortfolioHistoricalBar])
def test_each_model_docstring_has_an_attribute_entry_per_field(model: type):
    doc = inspect.getdoc(model) or ""
    attributes = doc.split("Attributes:", 1)[1]

    for field in dataclasses.fields(model):
        assert re.search(rf"^    {field.name}: ", attributes, re.MULTILINE), field.name
    assert ".raw" in doc
    assert "None" in doc


# AC-001-7: the reference page

SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("history"), "greenrobin_stocks"))


def method_text(section: str, name: str) -> str:
    """The part of a client's section documenting ``name``, up to the next method."""
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}
    begin = starts[name]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    return words(section[begin:end])


@SPHINX
@pytest.mark.parametrize("model", [PortfolioHistoricalSeries, PortfolioHistoricalBar])
def test_the_page_documents_each_model_and_its_fields(page: dict[str, str], model: type):
    section = words(page[f"greenrobin_stocks.{model.__name__}"])

    assert words((inspect.getdoc(model) or "").splitlines()[0]) in section
    for field in dataclasses.fields(model):
        assert field.name in section, field.name


@SPHINX
@pytest.mark.parametrize("client_name", ["Client", "AsyncClient"])
def test_the_page_states_the_rule_the_values_and_the_raise(page: dict[str, str], client_name: str):
    text = method_text(page[f"greenrobin_stocks.{client_name}"], "get_historical_portfolio")

    assert words(DEFAULT_RULE) in text
    assert "DefaultAccountError" in text
    assert "ValueError" in text
    for value in (*INTERVALS, *SPANS, *BOUNDS):
        assert re.search(rf"(?<![\w]){re.escape(value)}(?![\w])", text), value


# ST-002 AC-002-1: load_phoenix_account is on neither client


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
