"""The history surface: login guard, signatures, filters, exports, docstrings, records and leaks."""

import dataclasses
import datetime
import inspect
import logging
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    CancelAllError,
    Client,
    DefaultAccountError,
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
from tests.docstring_raises import entries, raised, text_at
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    OPTION_ORDERS_URL,
    ORDER_CANCEL_URL,
    ORDER_ID,
    REFUSAL,
    account_query,
    list_page,
    register_listing,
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
NOT_A_SEQUENCE = (
    r"^account_number must be a string of ASCII letters and digits, or a sequence of them$"
)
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


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_each_account_method_takes_one_number_or_several(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert parameters["account_number"].annotation == str | Sequence[str] | None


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
    with pytest.raises(TypeError, match=NOT_A_SEQUENCE) as raised:
        getattr(client, name)(account_number=900000001)

    assert "900000001" not in str(raised.value)
    assert http.calls == []


# Each refused form: the argument, the error and its message.
REFUSED_FORMS = [
    pytest.param(({ACCOUNT_1}, TypeError, NOT_A_SEQUENCE), id="set"),
    pytest.param(((n for n in [ACCOUNT_1]), TypeError, NOT_A_SEQUENCE), id="generator"),
    pytest.param(
        (
            list[str](),
            ValueError,
            r"^account_number must name at least one account when it is a sequence$",
        ),
        id="empty-list",
    ),
    pytest.param(
        (
            [ACCOUNT_1, "90000 0002"],
            ValueError,
            r"^account_number\[1\] must be a non-empty string of ASCII letters and digits only$",
        ),
        id="malformed-entry",
    ),
    pytest.param(
        (
            (ACCOUNT_1, 900000002),
            TypeError,
            r"^account_number\[1\] must be a string of ASCII letters and digits$",
        ),
        id="entry-not-str",
    ),
]


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
@pytest.mark.parametrize("case", REFUSED_FORMS)
def test_a_refused_sequence_form_raises_and_sends_nothing(
    client: Client, http: HttpMock, name: str, case: tuple[object, type[Exception], str]
):
    account_number, error, message = case

    with pytest.raises(error, match=message) as raised:
        getattr(client, name)(account_number=account_number)

    assert "90000" not in str(raised.value)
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
    assert "agent_id" in (models.OptionOrder.__doc__ or "")
    assert "agent_id" not in field_names(models.OptionOrder)


def test_the_open_orders_docstring_states_the_window_the_constant_sets():
    doc = text_of(Client.get_all_open_option_orders.__doc__)

    assert f"{WINDOW_DAYS} days and 12 hours" in doc


READ_RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    TypeError,
    ValueError,
    DefaultAccountError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
}
# The settled texts every account method's entries open with.
SEQUENCE_ARG = (
    "The account or accounts to read (a ``str``, or a sequence of ``str``); ``None`` reads "
    "the default account."
)
SEQUENCE_TYPE_ERROR = (
    "``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a generator "
    "raises it too."
)
SEQUENCE_VALUE_ERROR = (
    "A number in ``account_number`` isn't ASCII letters and digits, the sequence is empty, "
    "or a number isn't one the listing holds, or matches two listed numbers only when letter case "
    "is ignored; a sequence's entry is named ``account_number[i]``"
)
DEFAULT_ACCOUNT_ERROR = (
    "Without ``account_number``, Robinhood lists no account, or lists several and marks none or "
    "several as the default"
)
LISTING_CLAUSE = (
    "a listed entry isn't a JSON object, or, without ``account_number``, has an ``is_default`` "
    "that can't be read, or, given ``account_number``, has an ``account_number`` that isn't a "
    "string; or, without ``account_number``, the default account has no number or one that isn't "
    "ASCII letters and digits"
)
ORDER_OF_ANOTHER_ACCOUNT = (
    "A page isn't a page of results, or links off Robinhood's hosts, or an order is of an account "
    "not asked for, or names none."
)
# The open read checks only the open orders it builds, so its entry says so.
UNASKED_ENTRY = {
    "get_all_option_orders": ORDER_OF_ANOTHER_ACCOUNT,
    "get_all_open_option_orders": ORDER_OF_ANOTHER_ACCOUNT.replace("an order", "an open order"),
}
RESULT_ORDER = (
    "in the order of the accounts given, each account's records in Robinhood's order; ``[]`` "
    "when there is none."
)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", ["get_all_option_orders", "get_all_open_option_orders"])
def test_each_reads_raises_section_names_each_error_it_raises(
    cls: type[Client] | type[AsyncClient], name: str
):
    assert raised(getattr(cls, name)) == READ_RAISES


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", ["get_all_option_orders", "get_all_open_option_orders"])
def test_each_read_states_the_accounts_it_reads_in_the_settled_words(
    cls: type[Client] | type[AsyncClient], name: str
):
    method = getattr(cls, name)
    found = {entry: text_of(text) for entry, text in entries(method).items()}
    doc = text_of(method.__doc__)

    assert doc.startswith("Read the default account's ")
    assert ", or those of the account or accounts given" in doc.split(". ")[0]
    assert f"account_number: {SEQUENCE_ARG}" in doc
    assert RESULT_ORDER in doc
    assert found["TypeError"].startswith(SEQUENCE_TYPE_ERROR)
    assert found["ValueError"].startswith(SEQUENCE_VALUE_ERROR + ".")
    assert found["DefaultAccountError"] == DEFAULT_ACCOUNT_ERROR + "."
    assert f"; or {LISTING_CLAUSE}" in found["UnreadableFieldError"]
    assert found["UnexpectedResponseError"] == UNASKED_ENTRY[name]


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_cancel_all_states_the_accounts_it_cancels_in_in_the_settled_words(
    cls: type[Client] | type[AsyncClient],
):
    method = cls.cancel_all_option_orders
    found = {entry: text_of(text) for entry, text in entries(method).items()}
    doc = text_of(method.__doc__)

    assert doc.startswith(
        "Cancel the default account's open orders, or those of the account or accounts given."
    )
    assert (
        "account_number: "
        + SEQUENCE_ARG.replace("to read", "to cancel in").replace(
            "reads the default account.", "cancels the default account's open orders."
        )
        in doc
    )
    assert found["TypeError"] == f"{SEQUENCE_TYPE_ERROR.removesuffix('.')}; no cancel is sent."
    assert found["ValueError"] == f"{SEQUENCE_VALUE_ERROR}; no cancel is sent."
    assert found["DefaultAccountError"] == f"{DEFAULT_ACCOUNT_ERROR}; no cancel is sent."
    assert found["UnreadableFieldError"] == (
        f"{LISTING_CLAUSE[0].upper()}{LISTING_CLAUSE[1:]}; no cancel is sent."
    )
    assert "Given an ``account_number``" not in doc
    assert (
        "An open order is of an account not asked for, or names none; no cancel is sent,"
        in found["UnexpectedResponseError"]
    )
    assert found["RequestFailedError"] == (
        "The account listing or history read failed; no cancel is sent."
    )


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
        UnexpectedResponseError,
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
    "cancel_all_option_orders": CANCEL_RAISES
    | {UnexpectedResponseError, CancelAllError, DefaultAccountError, UnreadableFieldError},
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
    "cancel_option_order": {
        "RequestFailedError": ["the cancel may have been accepted"],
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
    for where, warnings in MAY_HAVE_BEEN_ACCEPTED[name].items():
        text = text_at(getattr(cls, name), where)
        for warning in warnings:
            assert warning in text, warning


# No records of the slot's own, and no leak of an account number or an order id


def test_the_slot_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=list_page())

    client.get_all_option_orders()
    with pytest.raises(ValueError, match="order_id"):
        client.get_option_order_info("a/b")
    with pytest.raises(ValueError, match="account_number"):
        client.get_all_open_option_orders(account_number="")

    own = [r for r in caplog.records if r.name.startswith("greenrobin_stocks._option_orders")]
    assert own == []
    assert len(http.calls) == 2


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
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=first)
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError), leak_check(ACCOUNT_1, ORDER_ID) as check:
        client.get_all_option_orders(account_number=ACCOUNT_1)

    assert check.records
    assert len(http.calls) == 3
