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
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from tests.docstring_raises import entries, raised
from tests.option_orders.spreads.support import METHOD_NAMES

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# The RequestFailedError entry's may-have-been-placed warning, with where to look.
MAY_HAVE_BEEN_PLACED = [
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again."',
    "The recent order history is ``get_all_option_orders``, called with the ``account_number`` "
    "the order was placed with; an order that filled is no longer open, so the open orders "
    "alone won't show it.",
]
# The UnexpectedResponseError entry's may-have-been-placed warning, for a reply to the POST.
AFTER_THE_POST = (
    "After the POST, a reply that can't be read as an order, or holds no order id, raises it "
    "too, and the order may have been placed: see ``RequestFailedError``."
)
# The day-order expiry warning.
DAY_ORDER_EXPIRY = [
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    'close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).',
]
# Each Raises entry refused before the order is sent, with the sentence saying so.
REFUSED_BEFORE_SENDING = {
    "LoginRequiredError": "; nothing is sent.",
    "TypeError": "; nothing is sent.",
    "ValueError": "; no order is sent.",
    "OptionNotFoundError": "; no order is sent.",
    "AmbiguousOptionError": "; no order is sent.",
    "InactiveOptionError": "; no order is sent.",
    "NoTradableChainError": "; no order is sent.",
    "UnknownSymbolError": "; no order is sent.",
    "DefaultAccountError": "; no order is sent.",
    "IncompleteResponseError": "; no order is sent.",
    "UnexpectedResponseError": "; no order is sent.",
    "UnreadableFieldError": "; no order is sent.",
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("sentence", DAY_ORDER_EXPIRY)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_docstring_states_its_day_order_expiry_warning(cls: type, name: str, sentence: str):
    assert sentence in " ".join((inspect.getdoc(getattr(cls, name)) or "").split())


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_request_failed_entry_warns_the_order_may_have_been_placed(cls: type, name: str):
    entry = entries(getattr(cls, name))["RequestFailedError"]

    for warning in MAY_HAVE_BEEN_PLACED:
        assert warning in entry, warning


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_entry_refused_before_sending_says_nothing_was_sent(cls: type, name: str):
    found = entries(getattr(cls, name))

    for entry, sentence in REFUSED_BEFORE_SENDING.items():
        assert sentence in found[entry], entry


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_spread_method_names_inactive_option_error_in_raises(cls: type, name: str):
    assert InactiveOptionError in raised(getattr(cls, name))


@pytest.mark.parametrize("cls", CLIENTS)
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
        UnexpectedResponseError,
        UnreadableFieldError,
    }


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_unexpected_response_entry_warns_the_order_may_have_been_placed(cls: type, name: str):
    assert AFTER_THE_POST in entries(getattr(cls, name))["UnexpectedResponseError"]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_args_section_names_each_argument_in_order(cls: type, name: str):
    method = getattr(cls, name)
    arguments = [
        argument for argument in inspect.signature(method).parameters if argument != "self"
    ]

    assert list(entries(method, "Args")) == arguments
