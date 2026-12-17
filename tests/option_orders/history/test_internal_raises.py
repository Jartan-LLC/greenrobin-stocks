"""The option cancel routines' ``Raises:`` sections name every failure path their calls have.

A maintainer works from a routine's docstring, so each internal routine lists what its account
checks, listing read, page reads and model reads raise, as the stock twin ``cancel_all`` does,
and a pointer to another function names one the routine calls.
"""

import ast
import inspect
import re
from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    CancelAllError,
    DefaultAccountError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._option_orders._cancels.routines import (
    cancel_one_option_order,
    cancel_open_option_orders,
    list_open_option_orders,
)
from greenrobin_stocks._stock_orders._cancels.routines import cancel_all
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

# What checked_account_numbers, read_accounts_asked, the paged listing and the model raise.
READ_FAILURES: set[type[BaseException]] = {
    TypeError,
    ValueError,
    DefaultAccountError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
}
POINTER = re.compile(r"As ``(\w+)`` raises it")


def test_the_open_order_read_names_every_failure_of_its_reads():
    assert raised(list_open_option_orders) == READ_FAILURES


def test_cancel_all_names_its_reads_failures_and_the_cancel_all_error():
    assert raised(cancel_open_option_orders) == READ_FAILURES | {CancelAllError}


def test_option_cancel_all_names_what_its_stock_twin_names():
    assert raised(cancel_open_option_orders) == raised(cancel_all)


def called(function: Callable[..., object]) -> set[str]:
    """The names ``function``'s body calls directly."""
    tree = ast.parse(inspect.getsource(function))
    return {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }


def test_the_single_cancels_pointer_names_a_function_it_calls():
    pointer = POINTER.search(entries(cancel_one_option_order)["UnexpectedResponseError"])

    assert pointer is not None
    assert pointer.group(1) in called(cancel_one_option_order)
