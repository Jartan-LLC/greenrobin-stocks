"""The crypto history and cancel methods' surface: names, signatures, guard, docs.

The whole-surface test (``tests/client/test_surface.py``) also checks these methods against
the convention, and the two clients' parity.
"""

import dataclasses
import inspect
from collections.abc import Callable
from typing import Any, cast

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    CancelAllError,
    Client,
    CryptoOrder,
    LoginRequiredError,
    MultipleProductAccountsError,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
    _crypto,
)
from tests.conftest import HttpMock
from tests.crypto.support import LIVE_READ_ORDER_FIELDS, ORDER_ID_A, on_client
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

# Each method, its parameters after self, and its return annotation.
SIGNATURES: dict[str, tuple[list[tuple[str, object]], object]] = {
    "get_all_crypto_orders": ([], list[CryptoOrder]),
    "get_all_open_crypto_orders": ([], list[CryptoOrder]),
    "get_crypto_order_info": ([("order_id", str)], CryptoOrder),
    "cancel_crypto_order": ([("order_id", str)], CryptoOrder | None),
    "cancel_all_crypto_orders": ([], list[CryptoOrder]),
}
METHODS = tuple(SIGNATURES)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
MIXINS = [
    pytest.param(_crypto.SyncMethods, id="SyncMethods"),
    pytest.param(_crypto.AsyncMethods, id="AsyncMethods"),
]
# The names, their signatures, no info


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients(name: str):
    assert callable(getattr(Client, name))
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_its_signature(cls: type, name: str):
    signature = inspect.signature(getattr(cls, name))
    parameters = list(signature.parameters.values())[1:]
    expected, returns = SIGNATURES[name]

    assert [(p.name, p.annotation) for p in parameters] == expected
    assert all(p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD for p in parameters)
    assert all(p.default is inspect.Parameter.empty for p in parameters)
    assert signature.return_annotation == returns
    assert "info" not in signature.parameters


CALLS_WITH_INFO: list[Any] = [
    pytest.param(
        on_client(lambda c: cast("Any", c).get_all_crypto_orders(info=False)), id="history"
    ),
    pytest.param(
        on_client(lambda c: cast("Any", c).get_all_open_crypto_orders(info=False)), id="open"
    ),
    pytest.param(
        on_client(lambda c: cast("Any", c).get_crypto_order_info(ORDER_ID_A, info=False)),
        id="details",
    ),
    pytest.param(
        on_client(lambda c: cast("Any", c).cancel_crypto_order(ORDER_ID_A, info=False)),
        id="cancel",
    ),
    pytest.param(
        on_client(lambda c: cast("Any", c).cancel_all_crypto_orders(info=False)), id="cancel-all"
    ),
]


@pytest.mark.parametrize("call", CALLS_WITH_INFO)
def test_passing_info_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises(TypeError, match=r"info"):
        call(client)

    assert http.calls == []


def test_no_new_export_and_crypto_order_still_exported():
    assert "CryptoOrder" in _crypto.__all__
    assert "CryptoOrder" in greenrobin_stocks.__all__
    assert not set(METHODS) & set(_crypto.__all__)
    assert greenrobin_stocks.CryptoOrder is CryptoOrder
    assert not set(METHODS) & set(greenrobin_stocks.__all__)


def test_crypto_order_declares_the_history_fields_after_updated_at():
    names = [field.name for field in dataclasses.fields(cast("Any", CryptoOrder))]
    history_fields = ("cancel_url", "average_price", "last_transaction_at", *LIVE_READ_ORDER_FIELDS)

    assert set(history_fields) <= set(names)
    assert all(names.index(name) > names.index("updated_at") for name in history_fields)


# Every method refuses a client not logged in, before any request

GUARDED: list[Any] = [
    pytest.param(on_client(lambda c: c.get_all_crypto_orders()), id="get_all_crypto_orders"),
    pytest.param(
        on_client(lambda c: c.get_all_open_crypto_orders()), id="get_all_open_crypto_orders"
    ),
    pytest.param(
        on_client(lambda c: c.get_crypto_order_info(ORDER_ID_A)), id="get_crypto_order_info"
    ),
    pytest.param(on_client(lambda c: c.cancel_crypto_order(ORDER_ID_A)), id="cancel_crypto_order"),
    pytest.param(on_client(lambda c: c.cancel_all_crypto_orders()), id="cancel_all_crypto_orders"),
]


def test_the_guard_covers_every_method():
    assert [param.id for param in GUARDED] == list(METHODS)


@pytest.mark.parametrize("call", GUARDED)
def test_each_method_needs_a_logged_in_client(
    logged_out_client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises(
        LoginRequiredError, match=r"needs a logged-in client: call login\(\) first$"
    ):
        call(logged_out_client)

    assert http.calls == []


# What each docstring states, the same on both mixins


def doc_of(mixin: type, name: str) -> str:
    """The method's docstring with its line breaks and indents folded into single spaces."""
    return " ".join((inspect.getdoc(getattr(mixin, name)) or "").split())


# The Raises entries each method has beyond the ones every method has.
RAISED: dict[str, set[type[BaseException]]] = {
    "get_all_crypto_orders": {UnexpectedResponseError, MultipleProductAccountsError},
    "get_all_open_crypto_orders": {UnexpectedResponseError, MultipleProductAccountsError},
    "get_crypto_order_info": {TypeError, ValueError, RequestRefusedError, UnexpectedResponseError},
    "cancel_crypto_order": {TypeError, ValueError},
    "cancel_all_crypto_orders": {
        CancelAllError,
        UnexpectedResponseError,
        MultipleProductAccountsError,
    },
}
# Each cancel's Raises entries refused before its cancel is sent, with the sentence saying so.
REFUSED_BEFORE_SENDING: dict[str, dict[str, str]] = {
    "cancel_crypto_order": {
        "LoginRequiredError": "; nothing is sent.",
        "TypeError": "; nothing is sent.",
        "ValueError": "; nothing is sent.",
    },
    "cancel_all_crypto_orders": {
        "LoginRequiredError": "; nothing is sent.",
        "RequestFailedError": (
            "The crypto account read or the history read failed; no cancel is sent."
        ),
        "UnexpectedResponseError": "; no cancel is sent.",
        "MultipleProductAccountsError": "; no cancel is sent.",
    },
}


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_what_it_returns_and_raises(mixin: type, name: str):
    doc = doc_of(mixin, name)
    # A cancel's one answer is its POST's reply, which can't raise UnreadableFieldError, and
    # cancel-all counts an open order it can't read instead of raising.
    cancels = ("cancel_crypto_order", "cancel_all_crypto_orders")
    unreadable: set[type[BaseException]] = set() if name in cancels else {UnreadableFieldError}

    assert "Returns:" in doc
    assert raised(getattr(mixin, name)) == {
        LoginRequiredError,
        RequestFailedError,
        *RAISED[name],
        *unreadable,
    }
    assert ">>>" not in doc


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", REFUSED_BEFORE_SENDING)
def test_each_cancel_says_a_refused_call_sends_nothing(mixin: type, name: str):
    found = entries(getattr(mixin, name))

    for error, sentence in REFUSED_BEFORE_SENDING[name].items():
        assert sentence in found[error], error


# Each cancel's warnings that a cancel may have been accepted, anywhere in its docstring.
MAY_HAVE_BEEN_ACCEPTED = {
    "cancel_crypto_order": ["Robinhood may have cancelled the order"],
    "cancel_all_crypto_orders": [
        "or for an answer it can't read, though Robinhood may have cancelled the order.",
        "stops the run at once, with a note in ``__notes__`` saying the cancel it stopped may "
        "have been accepted",
    ],
}


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", MAY_HAVE_BEEN_ACCEPTED)
def test_each_cancel_warns_a_cancel_may_have_been_accepted(mixin: type, name: str):
    doc = doc_of(mixin, name)

    for warning in MAY_HAVE_BEEN_ACCEPTED[name]:
        assert warning in doc, warning
