"""History's surface: the login guard, signatures, exports, docstrings, no records of its own."""

import inspect
import logging
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model, declared_fields
from greenrobin_stocks._stock_orders import _history
from greenrobin_stocks._stock_orders._history import models
from greenrobin_stocks._stock_orders._history.vocabulary import ACCOUNTS_PER_REQUEST
from tests.accounts.selection.support import ACCOUNTS
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised
from tests.stock_orders.history.fixtures import (
    ORDERS_URL,
    RECORDED_ACCOUNT,
    answer_listing,
    register_list,
)

pytestmark = pytest.mark.unit

METHODS = ("get_all_stock_orders", "get_stock_order_info", "find_stock_orders")
CALLS = [
    pytest.param("get_all_stock_orders", (), id="get_all_stock_orders"),
    pytest.param("get_stock_order_info", ("synthetic-id",), id="get_stock_order_info"),
    pytest.param("find_stock_orders", (), id="find_stock_orders"),
]
EXPORTS = ["StockOrder", "StockOrderExecution", "StockOrderNotional"]
HISTORY_DIR = Path(_history.__file__).parent
# The slot root and _history only: each sibling sub-package's own tests check its modules.
OWN_MODULES = sorted([HISTORY_DIR.parent / "__init__.py", *HISTORY_DIR.rglob("*.py")])
SIZE_RULE_NOQA = re.compile(r"noqa: .*(PLR0911|PLR0912|PLR0913|PLR0915|C901)")
LIMITATIONS = Path(__file__).resolve().parents[2] / "examples" / "pages" / "limitations.md"


@pytest.mark.parametrize(("name", "arguments"), CALLS)
def test_each_method_raises_on_a_logged_out_client_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str, arguments: tuple[str, ...]
):
    with pytest.raises(LoginRequiredError, match=name):
        getattr(logged_out_client, name)(*arguments)

    assert http.calls == []


# The convention and the signatures


@pytest.mark.parametrize("mixin", [_history.SyncMethods, _history.AsyncMethods])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert "info" not in inspect.signature(sync_method).parameters


def test_the_history_takes_its_filters_keyword_only_with_default_none():
    parameters = inspect.signature(Client.get_all_stock_orders).parameters

    assert list(parameters) == ["self", "account_number", "start_date"]
    for name in ("account_number", "start_date"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters[name].default is None


@pytest.mark.parametrize("name", ["get_all_stock_orders", "find_stock_orders"])
def test_account_number_takes_one_number_or_a_sequence_of_them(name: str):
    parameter = inspect.signature(getattr(Client, name)).parameters["account_number"]

    assert parameter.annotation == str | Sequence[str] | None


def test_a_filter_passed_by_position_raises_before_sending(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_all_stock_orders(RECORDED_ACCOUNT)  # pyright: ignore[reportCallIssue] -- refused call

    assert http.calls == []


def test_matching_takes_keywords_only_with_account_number_defaulting_to_none():
    parameters = list(inspect.signature(Client.find_stock_orders).parameters.values())

    assert [(p.name, p.kind) for p in parameters[1:]] == [
        ("account_number", inspect.Parameter.KEYWORD_ONLY),
        ("filters", inspect.Parameter.VAR_KEYWORD),
    ]
    assert parameters[1].default is None


def test_no_function_of_history_or_the_slot_root_silences_a_size_rule():
    for path in OWN_MODULES:
        assert not SIZE_RULE_NOQA.search(path.read_text(encoding="utf-8")), path


# Exports and docstrings


def test_the_models_are_exported_from_the_package_in_order():
    exported = [name for name in greenrobin_stocks.__all__ if name in EXPORTS]

    assert exported == EXPORTS
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_history, name)


@pytest.mark.parametrize(
    "model",
    [models.StockOrder, models.StockOrderExecution, models.StockOrderNotional],
    ids=EXPORTS,
)
def test_each_models_docstring_lists_its_fields_and_raw(model: type[Model]):
    doc = model.__doc__ or ""

    for name in declared_fields(model):
        assert re.search(rf"^\s+{name}: ", doc, re.MULTILINE), name
    assert ".raw" in doc


def test_the_stock_order_docstring_names_an_undeclared_key():
    assert "ftt_fees" in (models.StockOrder.__doc__ or "")
    assert "ftt_fees" not in declared_fields(models.StockOrder)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_find_stock_orders_raises_section_names_each_error_it_raises(
    cls: type[Client] | type[AsyncClient],
):
    assert raised(cls.find_stock_orders) == {
        LoginRequiredError,
        ValueError,
        TypeError,
        DefaultAccountError,
        UnknownSymbolError,
        IncompleteResponseError,
        RequestFailedError,
        UnexpectedResponseError,
        UnreadableFieldError,
    }


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_get_all_stock_orders_raises_section_names_each_error_it_raises(
    cls: type[Client] | type[AsyncClient],
):
    assert raised(cls.get_all_stock_orders) == {
        LoginRequiredError,
        TypeError,
        ValueError,
        DefaultAccountError,
        RequestFailedError,
        UnexpectedResponseError,
        UnreadableFieldError,
    }


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_get_stock_order_infos_raises_section_names_each_error_it_raises(
    cls: type[Client] | type[AsyncClient],
):
    assert raised(cls.get_stock_order_info) == {
        LoginRequiredError,
        TypeError,
        ValueError,
        RequestFailedError,
        RequestRefusedError,
        UnexpectedResponseError,
        UnreadableFieldError,
    }


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_the_history_docstring_states_the_accounts_per_request_the_constant_sets(
    cls: type[Client] | type[AsyncClient],
):
    text = " ".join((cls.get_all_stock_orders.__doc__ or "").split())

    assert f"up to {ACCOUNTS_PER_REQUEST} accounts are read with one request" in text


def test_the_limitations_page_states_the_accounts_per_request_the_constant_sets():
    text = " ".join(LIMITATIONS.read_text(encoding="utf-8").split())

    assert f"for stock orders, in requests of up to {ACCOUNTS_PER_REQUEST} accounts" in text


# No records of the slot's own


def test_the_slot_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_listing(http)
    register_list(http)

    client.get_all_stock_orders()
    with pytest.raises(ValueError, match="order_id"):
        client.get_stock_order_info("a/b")
    with pytest.raises(ValueError, match="stat"):
        client.find_stock_orders(stat="filled")

    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks._stock_orders")] == []
    assert [str(call.request.url.copy_with(query=None)) for call in http.calls[:2]] == [
        ACCOUNTS,
        ORDERS_URL,
    ]
    assert len(http.calls) == 3
