"""The cancels' surface: the login guard, signatures, docstrings, imports, no records of its own."""

import inspect
import logging
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    CancelAllError,
    Client,
    DefaultAccountError,
    LoginRequiredError,
    RequestFailedError,
    StockOrder,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._stock_orders import _cancels
from greenrobin_stocks._stock_orders._cancels.window import LOOKBACK_SECONDS
from greenrobin_stocks._stock_orders._history.vocabulary import ACCOUNTS_PER_REQUEST
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised, text_at
from tests.stock_orders.cancels.support import (
    FULL_QUERY,
    ORDERS_URL,
    cancel_answer,
    cancel_url,
    open_orders,
    page,
)
from tests.stock_orders.history.fixtures import answer_listing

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
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
CANCEL_RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    TypeError,
    ValueError,
    RequestFailedError,
}
# The errors of a read that lists the accounts first and checks each order it builds.
ACCOUNT_READ_RAISES: set[type[BaseException]] = {
    DefaultAccountError,
    UnexpectedResponseError,
    UnreadableFieldError,
}
RAISES = {
    "get_all_open_stock_orders": CANCEL_RAISES | ACCOUNT_READ_RAISES,
    "cancel_stock_order": CANCEL_RAISES,
    "cancel_all_stock_orders": CANCEL_RAISES | ACCOUNT_READ_RAISES | {CancelAllError},
}
# Each Raises entry refused before a cancel is sent, with the sentence saying so.
REFUSED_BEFORE_SENDING = {
    "cancel_stock_order": {
        "LoginRequiredError": "; nothing is sent.",
        "TypeError": "; nothing is sent.",
        "ValueError": "; nothing is sent.",
    },
    "cancel_all_stock_orders": {
        "LoginRequiredError": "; nothing is sent.",
        "TypeError": "; no cancel is sent.",
        "ValueError": "; no cancel is sent.",
        "DefaultAccountError": "; no cancel is sent.",
        "UnreadableFieldError": "; no cancel is sent.",
        "UnexpectedResponseError": "; no cancel is sent,",
        "RequestFailedError": "; no cancel is sent.",
    },
}
# Each cancel's warnings that a cancel may have been accepted, by where each stands: anywhere in
# the docstring, or in one Raises entry.
MAY_HAVE_BEEN_ACCEPTED = {
    "cancel_stock_order": {
        "RequestFailedError": ["the cancel may have been accepted"],
    },
    "cancel_all_stock_orders": {
        "docstring": [
            "the cancel it stopped during may have been accepted",
            "one whose reply can't be read counts as failed, though Robinhood may have accepted it",
        ],
    },
}


def doc(cls: type, name: str) -> str:
    """The method's docstring with its line breaks and indents collapsed to single spaces."""
    return " ".join((getattr(cls, name).__doc__ or "").split())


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
def test_each_method_has_one_signature_on_both_clients_and_a_raises_section(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert "info" not in inspect.signature(sync_method).parameters
    assert sync_method.__doc__
    assert "Raises:" in sync_method.__doc__
    assert ">>>" not in sync_method.__doc__


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_the_account_methods_take_account_number_keyword_only_with_default_none(name: str):
    signature = inspect.signature(getattr(Client, name))

    assert list(signature.parameters) == ["self", "account_number"]
    parameter = signature.parameters["account_number"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is None
    assert parameter.annotation == str | Sequence[str] | None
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


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_the_docstring_states_the_window_the_constant_sets(name: str):
    assert f"the last {LOOKBACK_SECONDS // 86_400} days" in doc(Client, name)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_the_docstring_states_the_accounts_per_request_the_constant_sets(cls: type, name: str):
    assert f"up to {ACCOUNTS_PER_REQUEST} accounts are read with one request" in doc(cls, name)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", RAISES)
def test_each_cancels_raises_section_names_each_error_it_raises(cls: type, name: str):
    assert raised(getattr(cls, name)) == RAISES[name]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", REFUSED_BEFORE_SENDING)
def test_each_entry_refused_before_sending_says_nothing_was_sent(cls: type, name: str):
    found = entries(getattr(cls, name))

    for entry, sentence in REFUSED_BEFORE_SENDING[name].items():
        assert sentence in found[entry], entry


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", MAY_HAVE_BEEN_ACCEPTED)
def test_each_cancel_warns_a_cancel_may_have_been_accepted(cls: type, name: str):
    for where, warnings in MAY_HAVE_BEEN_ACCEPTED[name].items():
        text = text_at(getattr(cls, name), where)
        for warning in warnings:
            assert warning in text, warning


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
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(order))
    http.post(cancel_url(order["id"]), json=cancel_answer())

    client.cancel_all_stock_orders()
    with pytest.raises(ValueError, match="order_id"):
        client.cancel_stock_order("a/b")

    assert len(http.calls) == 3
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
