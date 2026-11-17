"""CAP-002 ST-001 AC-001-2 and ST-003 AC-003-4: every method checks the login before any request.

Each of the twelve, ``order_sell_option_stop_limit`` and its twin included (#28), is called with
otherwise valid arguments on a client that isn't logged in, on both clients. The mock serves
every read and the POST, so only the guard can keep the transport empty.
"""

import pytest

from greenrobin_stocks import Client, LoginRequiredError
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    METHODS,
    answer_placement,
    call,
    exactly,
    place,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_naming_the_method_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    with pytest.raises(
        LoginRequiredError, match=exactly(f"{name} can only be called when logged in")
    ):
        call(logged_out_client, name)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_the_guard_runs_before_the_arguments_are_checked(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        place(logged_out_client, name, quantity=1.5, time_in_force="never")

    assert http.calls == []
