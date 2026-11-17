"""The login guard on the three spread methods (AC-001-2): nothing is sent logged out."""

import pytest

from greenrobin_stocks import Client, LoginRequiredError
from tests.conftest import HttpMock
from tests.option_orders.spreads.support import METHODS, Call, contract_legs

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m[0])
def test_a_logged_out_client_raises_naming_the_method_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, method: Call
):
    name, args, keywords = method

    with pytest.raises(LoginRequiredError, match=name):
        getattr(logged_out_client, name)(*args, spread=contract_legs(), **keywords)

    assert http.calls == []
