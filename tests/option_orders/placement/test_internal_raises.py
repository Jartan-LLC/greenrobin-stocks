"""The placement routines' Raises name what their lookups and account read raise.

``place_single_leg`` and ``place_spread`` run ``find_option`` on each option, then
``place_order``, which reads the account and sends the POST; each Raises section names the
errors of both. The checks read the exceptions the sections name, never their wording.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    DefaultAccountError,
    InactiveOptionError,
    IncompleteResponseError,
    NoTradableChainError,
    OptionNotFoundError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._option_orders._placement import place_order, place_single_leg
from greenrobin_stocks._option_orders._spreads.pipeline import place_spread
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

# What find_option raises on a contract or id lookup and its opening rule.
LOOKUP_ERRORS: set[type[BaseException]] = {
    OptionNotFoundError,
    AmbiguousOptionError,
    NoTradableChainError,
    UnknownSymbolError,
    InactiveOptionError,
    IncompleteResponseError,
}
# What place_order raises on its account read and its POST.
ACCOUNT_ERRORS: set[type[BaseException]] = {
    ValueError,
    DefaultAccountError,
    UnexpectedResponseError,
    UnreadableFieldError,
    RequestFailedError,
}


@pytest.mark.parametrize("routine", [place_single_leg, place_spread])
def test_a_placing_routine_names_its_lookup_and_account_errors(routine: Callable[..., object]):
    assert (LOOKUP_ERRORS | ACCOUNT_ERRORS) - raised(routine) == set()


def test_place_order_names_its_account_read_errors():
    assert ACCOUNT_ERRORS - raised(place_order) == set()
