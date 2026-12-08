"""The order methods that take a contract name ``AmbiguousOptionError`` in their Raises sections.

An index contract two of the index's chains list raises it, so every method that looks an
option up by contract, a spread included, says so, on ``Client`` and ``AsyncClient``.
"""

import pytest

from greenrobin_stocks import AmbiguousOptionError, AsyncClient, Client
from tests.docstring_raises import raised
from tests.option_orders.index.payloads import CONTRACT_METHODS, SPREAD_METHODS

pytestmark = pytest.mark.unit

CLIENTS = pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])


@CLIENTS
@pytest.mark.parametrize("name", CONTRACT_METHODS + SPREAD_METHODS)
def test_each_contract_method_names_ambiguous_option_error_in_raises(cls: type, name: str):
    assert AmbiguousOptionError in raised(getattr(cls, name))
