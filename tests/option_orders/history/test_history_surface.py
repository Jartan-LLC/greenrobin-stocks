"""The history surface: login guard, signatures, filters, exports, docstrings, records and leaks."""

import dataclasses
import datetime
import inspect
import logging
import re
from pathlib import Path
from typing import Any, cast

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    CancelAllError,
    Client,
    LoginRequiredError,
    OptionOrder,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model
from greenrobin_stocks._option_orders import _history
from greenrobin_stocks._option_orders._history import models
from greenrobin_stocks._option_orders._history.window import WINDOW_DAYS
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    OPTION_ORDERS_URL,
    ORDER_CANCEL_URL,
    ORDER_ID,
    REFUSAL,
    list_page,
    two_pages,
)
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

METHODS = (
    "get_all_option_orders",
    "get_option_order_info",
    "get_all_open_option_orders",
    "cancel_option_order",
    "cancel_all_option_orders",
)
CALLS = [
    pytest.param("get_all_option_orders", (), id="get_all_option_orders"),
    pytest.param("get_option_order_info", (ORDER_ID,), id="get_option_order_info"),
    pytest.param("get_all_open_option_orders", (), id="get_all_open_option_orders"),
    pytest.param("cancel_option_order", (ORDER_ID,), id="cancel_option_order"),
    pytest.param("cancel_all_option_orders", (), id="cancel_all_option_orders"),
]
ACCOUNT_METHODS = (
    "get_all_option_orders",
    "get_all_open_option_orders",
    "cancel_all_option_orders",
)
ACCOUNT_ONLY_METHODS = ("get_all_open_option_orders", "cancel_all_option_orders")
RETURNS: dict[str, object] = {
    "get_all_option_orders": list[OptionOrder],
    "get_option_order_info": OptionOrder,
    "get_all_open_option_orders": list[OptionOrder],
    "cancel_option_order": OptionOrder | None,
    "cancel_all_option_orders": list[OptionOrder],
}
EXPORTS = ["OptionOrder", "OptionOrderLeg", "OptionOrderExecution"]
HISTORY_DIR = Path(_history.__file__).parent
# The slot root and _history only: each sibling sub-package's own tests cover it.
OWN_MODULES = sorted([HISTORY_DIR.parent / "__init__.py", *HISTORY_DIR.rglob("*.py")])
SIZE_RULE_NOQA = re.compile(r"noqa: .*(PLR0911|PLR0912|PLR0913|PLR0915|C901)")


def field_names(model: type[Model]) -> list[str]:
    """The fields ``model`` declares; the model base makes every model a dataclass."""
    return [field.name for field in dataclasses.fields(cast("Any", model))]


def text_of(doc: str | None) -> str:
    """A docstring with its line breaks and indents read as single spaces."""
    return " ".join((doc or "").split())


# The login guard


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
    assert inspect.signature(sync_method).return_annotation == RETURNS[name]


def test_the_history_takes_its_filters_keyword_only_with_default_none():
    parameters = inspect.signature(Client.get_all_option_orders).parameters

    assert list(parameters) == ["self", "account_number", "start_date"]
    for name in ("account_number", "start_date"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters[name].default is None


@pytest.mark.parametrize("name", ACCOUNT_ONLY_METHODS)
def test_the_account_only_methods_take_the_account_keyword_only_with_default_none(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert list(parameters) == ["self", "account_number"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None


@pytest.mark.parametrize("name", ["get_all_option_orders", "get_all_open_option_orders"])
def test_an_account_passed_by_position_raises_before_sending(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(TypeError):
        getattr(client, name)(ACCOUNT_1)

    assert http.calls == []


def test_no_function_of_history_or_the_slot_root_silences_a_size_rule():
    for path in OWN_MODULES:
        assert not SIZE_RULE_NOQA.search(path.read_text(encoding="utf-8")), path


# The filters, checked before anything is sent


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_an_empty_account_number_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(
        ValueError,
        match=r"^account_number must be a non-empty string of ASCII letters and digits only$",
    ):
        getattr(client, name)(account_number="")

    assert http.calls == []


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
@pytest.mark.parametrize(
    "account_number",
    [
        pytest.param(" ", id="blank"),
        pytest.param(f"{ACCOUNT_1},900000002", id="comma-list"),
        pytest.param(f"{ACCOUNT_1} ", id="trailing-space"),
        pytest.param("Ä1234567", id="non-ascii"),
    ],
)
def test_an_account_number_of_anything_but_ascii_letters_and_digits_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str, account_number: str
):
    with pytest.raises(
        ValueError,
        match=r"^account_number must be a non-empty string of ASCII letters and digits only$",
    ):
        getattr(client, name)(account_number=account_number)

    assert http.calls == []


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_an_account_number_that_isnt_a_string_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(
        TypeError, match=r"^account_number must be a string of ASCII letters and digits$"
    ) as raised:
        getattr(client, name)(account_number=900000001)

    assert "900000001" not in str(raised.value)
    assert http.calls == []


def test_a_start_date_of_a_refused_type_is_refused_and_sends_nothing(
    client: Client, http: HttpMock
):
    with pytest.raises(
        TypeError,
        match=r"^start_date must be a datetime with a time zone, a datetime\.date or a str, "
        r"not int$",
    ):
        client.get_all_option_orders(start_date=20260102)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize("value", ["", "  "], ids=["empty", "blank"])
def test_an_empty_or_blank_start_date_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, value: str
):
    with pytest.raises(ValueError, match=r"^start_date must not be empty or blank$"):
        client.get_all_option_orders(start_date=value)

    assert http.calls == []


def test_a_naive_datetime_start_date_is_refused_and_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(
        TypeError, match=r"^start_date must be a datetime with a time zone, not a naive datetime; "
    ):
        client.get_all_option_orders(start_date=datetime.datetime(2026, 1, 2, 9, 30))  # noqa: DTZ001

    assert http.calls == []


# Exports and docstrings


def test_the_models_are_exported_from_the_package_in_order():
    exported = [name for name in greenrobin_stocks.__all__ if name in EXPORTS]

    assert exported == EXPORTS
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_history, name)


@pytest.mark.parametrize(
    "model",
    [models.OptionOrder, models.OptionOrderLeg, models.OptionOrderExecution],
    ids=EXPORTS,
)
def test_each_models_docstring_lists_its_fields_and_raw(model: type[Model]):
    doc = model.__doc__ or ""

    for name in field_names(model):
        assert re.search(rf"^\s+{name}: ", doc, re.MULTILINE), name
    assert ".raw" in doc


def test_the_option_order_docstring_names_an_undeclared_key():
    assert "form_source" in (models.OptionOrder.__doc__ or "")
    assert "form_source" not in field_names(models.OptionOrder)


def test_the_open_orders_docstring_states_the_window_the_constant_sets():
    doc = text_of(Client.get_all_open_option_orders.__doc__)

    assert f"{WINDOW_DAYS} days and 12 hours" in doc


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_get_option_order_infos_raises_section_names_each_error_it_raises(
    cls: type[Client] | type[AsyncClient],
):
    assert raised(cls.get_option_order_info) == {
        LoginRequiredError,
        TypeError,
        ValueError,
        RequestFailedError,
        RequestRefusedError,
        UnreadableFieldError,
    }


CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
CANCEL_RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    TypeError,
    ValueError,
    RequestFailedError,
}
RAISES = {
    "cancel_option_order": CANCEL_RAISES,
    "cancel_all_option_orders": CANCEL_RAISES | {UnexpectedResponseError, CancelAllError},
}
# Each Raises entry refused before a cancel is sent, with the sentence saying so.
REFUSED_BEFORE_SENDING = {
    "cancel_option_order": {
        "LoginRequiredError": "; nothing is sent.",
        "TypeError": "; nothing is sent.",
        "ValueError": "; nothing is sent.",
    },
    "cancel_all_option_orders": {
        "LoginRequiredError": "; nothing is sent.",
        "TypeError": "; nothing is sent.",
        "ValueError": "; nothing is sent.",
        "UnexpectedResponseError": "; no cancel is sent,",
        "RequestFailedError": "; no cancel is sent.",
    },
}
# Each cancel's warnings that a cancel may have been accepted, by where each stands: anywhere in
# the docstring, or in one Raises entry.
MAY_HAVE_BEEN_ACCEPTED = {
    "cancel_option_order": {
        "RequestFailedError": [
            "the cancel may have been accepted, so re-read the order rather than cancel it again."
        ],
    },
    "cancel_all_option_orders": {
        "docstring": [
            "the cancel it stopped during may have been accepted",
            "A cancel whose reply can't be read counts as failed, though Robinhood may have "
            "accepted it.",
        ],
    },
}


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
    found = entries(getattr(cls, name))

    for where, warnings in MAY_HAVE_BEEN_ACCEPTED[name].items():
        text = text_of(getattr(cls, name).__doc__) if where == "docstring" else found[where]
        for warning in warnings:
            assert warning in text, warning


# No records of the slot's own, and no leak of an account number or an order id


def test_the_slot_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    http.get(OPTION_ORDERS_URL, query={}, json=list_page())

    client.get_all_option_orders()
    with pytest.raises(ValueError, match="order_id"):
        client.get_option_order_info("a/b")
    with pytest.raises(ValueError, match="account_number"):
        client.get_all_open_option_orders(account_number="")

    own = [r for r in caplog.records if r.name.startswith("greenrobin_stocks._option_orders")]
    assert own == []
    assert len(http.calls) == 1


def test_a_refused_cancel_leaks_neither_the_order_id_nor_the_account(
    client: Client, http: HttpMock
):
    http.post(ORDER_CANCEL_URL, status=400, json=REFUSAL)

    with pytest.raises(RequestRefusedError), leak_check(ORDER_ID, ACCOUNT_1) as check:
        client.cancel_option_order(ORDER_ID)

    assert check.records
    assert len(http.calls) == 1


def test_a_failed_page_leaks_neither_the_account_nor_an_order_id(client: Client, http: HttpMock):
    first, _ = two_pages()
    http.get(OPTION_ORDERS_URL, query={"account_numbers": ACCOUNT_1}, json=first)
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError), leak_check(ACCOUNT_1, ORDER_ID) as check:
        client.get_all_option_orders(account_number=ACCOUNT_1)

    assert check.records
    assert len(http.calls) == 2
