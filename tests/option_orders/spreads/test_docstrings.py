"""The three methods' docstrings: their safety warnings and section names, never the whole text.

Whitespace is collapsed and only the warnings are checked, so a rewrap doesn't break the
test. Each method's Raises section also names ``InactiveOptionError``.
"""

import inspect

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    AsyncClient,
    Client,
    DefaultAccountError,
    InactiveOptionError,
    IncompleteResponseError,
    LoginRequiredError,
    NoTradableChainError,
    OptionNotFoundError,
    RequestFailedError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from tests.docstring_raises import raised
from tests.option_orders.spreads.support import METHOD_NAMES
from tests.stock_orders.docstring_entries import entries

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# A refusal sends nothing, an order may have been placed, and a day order expires.
PHRASES = [
    "LoginRequiredError: The client isn't logged in; nothing is sent.",
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again."',
    "The recent order history is ``get_all_option_orders``; an order that filled is no longer "
    "open, so the open orders alone won't show it.",
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    'close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).',
]


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_docstring_is_the_same_on_both_clients(name: str):
    assert inspect.getdoc(getattr(Client, name)) == inspect.getdoc(getattr(AsyncClient, name))


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_docstring_states_its_required_phrases(name: str, phrase: str):
    assert phrase in " ".join((inspect.getdoc(getattr(Client, name)) or "").split())


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_spread_method_names_inactive_option_error_in_raises(cls: type, name: str):
    assert InactiveOptionError in raised(getattr(cls, name))


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_raises_section_names_each_error_a_spread_raises(cls: type, name: str):
    assert raised(getattr(cls, name)) == {
        LoginRequiredError,
        TypeError,
        ValueError,
        OptionNotFoundError,
        AmbiguousOptionError,
        InactiveOptionError,
        NoTradableChainError,
        UnknownSymbolError,
        DefaultAccountError,
        IncompleteResponseError,
        RequestFailedError,
        UnreadableFieldError,
    }


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_args_section_names_each_argument_in_order(cls: type, name: str):
    method = getattr(cls, name)
    arguments = [
        argument for argument in inspect.signature(method).parameters if argument != "self"
    ]

    assert list(entries(method, "Args")) == arguments
