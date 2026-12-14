"""The single-leg order methods on both clients, and the placement names the package keeps.

The methods are read from the clients. The stage names are every name the ``_placement``
sub-package binds, read at run time, so the list stays complete wherever its modules sit.
"""

import inspect
from types import ModuleType

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._option_orders import _placement
from tests.option_orders.placement.support import METHODS

pytestmark = pytest.mark.unit

# The placement stage names, private to the option orders: all but dunders and its modules.
STAGE_NAMES = sorted(
    name
    for name, value in vars(_placement).items()
    if not name.startswith("__") and not isinstance(value, ModuleType)
)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_documented_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert inspect.iscoroutinefunction(async_method)
    assert inspect.getdoc(sync_method)


@pytest.mark.parametrize("name", STAGE_NAMES)
def test_no_stage_name_reaches_the_package(name: str):
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)
