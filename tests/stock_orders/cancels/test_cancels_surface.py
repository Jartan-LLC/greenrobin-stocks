"""The cancels' surface: the login guard, signatures, docstrings, imports, no records of its own."""

import inspect
import logging
import re
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginRequiredError, StockOrder
from greenrobin_stocks._stock_orders import _cancels
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.stock_orders.cancels.support import (
    FULL_QUERY,
    ORDERS_URL,
    cancel_answer,
    cancel_url,
    open_orders,
    page,
)

pytestmark = pytest.mark.unit

METHODS = ("get_all_open_stock_orders", "cancel_stock_order", "cancel_all_stock_orders")
ACCOUNT_METHODS = ("get_all_open_stock_orders", "cancel_all_stock_orders")
CALLS = [
    pytest.param("get_all_open_stock_orders", (), id="get_all_open_stock_orders"),
    pytest.param("cancel_stock_order", ("synthetic-id",), id="cancel_stock_order"),
    pytest.param("cancel_all_stock_orders", (), id="cancel_all_stock_orders"),
]
CANCELS_DIR = Path(_cancels.__file__).parent
OWN_MODULES = sorted(CANCELS_DIR.rglob("*.py"))
SIZE_RULE_NOQA = re.compile(r"noqa: .*(PLR0911|PLR0912|PLR0913|PLR0915|C901)")
# Held literally by the open-orders read's docstring.
WINDOW_PHRASES = (
    "365 days",
    "365 days and 12 hours",
    "US Eastern Time",
    "last updated more than about 365 days ago",
    "90-day",
    "stop-loss, stop-limit or trailing-stop",
    "every account",
    "cancel",
    "``cancel_all_stock_orders`` reads without this bound",
)
# Held literally by cancel-all's docstring.
CANCEL_ALL_PHRASES = (
    "whole order history",
    "last updated more than 365 days ago is cancelled too",
    "A cancel answered 429 or 503 fails as ``RetryLaterError`` too, and the run goes on to the next.",
    "stop-loss, stop-limit or trailing-stop",
    "every account",
)


def doc(name: str) -> str:
    """The method's docstring with its line breaks and indents collapsed to single spaces."""
    return " ".join((getattr(Client, name).__doc__ or "").split())


# The login guard


@pytest.mark.parametrize(("name", "arguments"), CALLS)
def test_each_method_raises_on_a_logged_out_client_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str, arguments: tuple[str, ...]
):
    with pytest.raises(LoginRequiredError, match=name):
        getattr(logged_out_client, name)(*arguments)

    assert http.calls == []


# The convention and the signatures


@pytest.mark.parametrize("mixin", [_cancels.SyncMethods, _cancels.AsyncMethods])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_and_docstring_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert "info" not in inspect.signature(sync_method).parameters
    assert sync_method.__doc__
    assert sync_method.__doc__ == async_method.__doc__
    assert "Raises:" in sync_method.__doc__
    assert ">>>" not in sync_method.__doc__


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_the_account_methods_take_account_number_keyword_only_with_default_none(name: str):
    signature = inspect.signature(getattr(Client, name))

    assert list(signature.parameters) == ["self", "account_number"]
    parameter = signature.parameters["account_number"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is None
    assert parameter.annotation == str | None
    assert signature.return_annotation == list[StockOrder]


def test_cancel_takes_order_id_by_position_or_keyword():
    signature = inspect.signature(Client.cancel_stock_order)

    assert list(signature.parameters) == ["self", "order_id"]
    parameter = signature.parameters["order_id"]
    assert parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameter.default is inspect.Parameter.empty
    assert parameter.annotation is str
    assert signature.return_annotation == StockOrder | None


def test_no_function_of_cancels_silences_a_size_rule():
    assert OWN_MODULES
    for path in OWN_MODULES:
        assert not SIZE_RULE_NOQA.search(path.read_text(encoding="utf-8")), path


# The docstrings


@pytest.mark.parametrize("phrase", WINDOW_PHRASES)
def test_the_open_orders_docstring_states_the_window_and_what_it_leaves_out(phrase: str):
    assert phrase in doc("get_all_open_stock_orders")


@pytest.mark.parametrize("phrase", CANCEL_ALL_PHRASES)
def test_cancel_alls_docstring_states_it_reads_the_whole_history(phrase: str):
    assert phrase in doc("cancel_all_stock_orders")
    assert "365 days and 12 hours" not in doc("cancel_all_stock_orders")


def test_cancel_alls_docstring_says_how_a_failure_leaves_the_orders():
    text = doc("cancel_all_stock_orders")

    assert "in the order read" in text
    assert "every open order it can name is tried" in text
    assert "cancel it in the Robinhood app" in text
    assert "read ``get_all_stock_orders`` for the orders that still have a ``cancel`` URL" in text
    assert "CancelAllError:" in text
    assert "``uncancelled``" in text
    for name in ("IncompleteResponseError", "UnreadableFieldError"):
        assert f"{name}:" not in text, name


def test_cancels_docstring_states_its_results_and_refusals():
    text = doc("cancel_stock_order")

    assert "resent only after a 401" in text
    assert "``None``" in text
    assert "StockOrder" in text
    for name in ("LoginRequiredError", "TypeError", "ValueError", "RequestFailedError"):
        assert f"{name}:" in text, name
    assert "``UnexpectedResponseError`` with the status and the reply as ``body``" in text


# No state, no export, no records


def test_cancels_exports_nothing_adds_no_client_doc_and_has_no_construction_hook():
    assert _cancels.__all__ == []
    assert _cancels.CLIENT_DOC == ""
    assert not hasattr(_cancels, "construct")


def test_the_clients_carry_the_three_methods_from_cancels():
    for name in METHODS:
        assert getattr(Client, name) is getattr(_cancels.SyncMethods, name)
        assert getattr(AsyncClient, name) is getattr(_cancels.AsyncMethods, name)


def test_cancels_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    (order,) = open_orders(1)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(order))
    http.post(cancel_url(order["id"]), json=cancel_answer())

    client.cancel_all_stock_orders()
    with pytest.raises(ValueError, match="order_id"):
        client.cancel_stock_order("a/b")

    assert len(http.calls) == 2
    assert caplog.records
    assert [r for r in caplog.records if r.name.startswith(_cancels.__name__)] == []


# Imports: _history and lower only, no time-zone database


@pytest.mark.parametrize("path", OWN_MODULES, ids=lambda p: p.name)
def test_no_module_imports_the_clients_the_root_the_slot_root_or_a_public_module(path: Path):
    names = list(imported(path))

    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "greenrobin_stocks._stock_orders" not in names


@pytest.mark.parametrize("path", OWN_MODULES, ids=lambda p: p.name)
def test_no_module_imports_placement_tax_lots_or_a_time_zone_database(path: Path):
    for name in imported(path):
        assert not name.startswith("greenrobin_stocks._stock_orders._placement"), name
        assert not name.startswith("greenrobin_stocks._stock_orders._tax_lots"), name
        assert name.split(".")[0] not in ("zoneinfo", "tzdata"), name
