"""The three methods' docstrings: phrases, never the whole text.

Whitespace is collapsed and only the required phrases are checked, so a rewrap or an added
paragraph doesn't break the test. Each method's Raises section also names
``InactiveOptionError``.
"""

import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client, InactiveOptionError
from tests.option_orders.spreads.support import METHOD_NAMES
from tests.sessions.test_renewal_raises import raised

pytestmark = pytest.mark.unit

PHRASES = [
    "``expiration_date``",
    "``strike``",
    "``option_type``",
    "``option_id``",
    "``effect``",
    "``action``",
    "``ratio_quantity``",
    "``expirationDate``",
    "``optionType``",
    "not both",
    "option lookup",
    "OptionNotFoundError",
    "AmbiguousOptionError",
    "NoTradableChainError",
    "UnknownSymbolError",
    "DefaultAccountError",
    "LoginRequiredError",
    "RequestFailedError",
    "UnreadableFieldError",
    "marks as the default",
    "net price",
    "whole number of cents",
    "no leg tick",
    "never rounds",
    "fewer than two legs",
    "the same option",
    "another symbol",
    "open orders",
    "the numeric-input rule refuses (``None``, ``bool``,",
    "``OptionOrder``",
    '``"gfd"`` by default',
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


@pytest.mark.parametrize("name", ["order_option_credit_spread", "order_option_debit_spread"])
def test_each_wrapper_says_it_is_order_option_spread_with_the_direction_fixed(name: str):
    doc = inspect.getdoc(getattr(Client, name)) or ""

    assert "``order_option_spread`` with the direction fixed" in doc
    assert "direction:" not in doc
