"""The harness's clients and the session hook: a logged-in one holds a hook, a logged-out one none.

A real login always installs the session hook, so ``build_client``'s logged-in client holds a
stand-in that does nothing, and its 401 is sent once more as a real session's is. A logged-out
client keeps ``NO_SESSION_HOOK``, which the request path treats as no hook: its 401 is final.
"""

import logging

import pytest

from greenrobin_stocks import Client, RequestRefusedError
from greenrobin_stocks._request import NO_SESSION_HOOK, JSONValue, request
from greenrobin_stocks._request.attempt import RESENDING
from greenrobin_stocks._request.settings import RequestSettings
from tests.conftest import HttpMock
from tests.harness import run_routine

pytestmark = pytest.mark.unit

URL = "https://api.robinhood.com/synthetic-harness-hook/"
PAYLOAD: JSONValue = {"synthetic": "order"}
DATA = {"ok": True}


@pytest.fixture(autouse=True)
def _info(caplog: pytest.LogCaptureFixture) -> None:  # pyright: ignore[reportUnusedFunction]
    caplog.set_level(logging.INFO)


def post(client: Client) -> object:
    return run_routine(client, request(client._state, "POST", URL, json=PAYLOAD))


def resends(caplog: pytest.LogCaptureFixture) -> int:
    return [record.msg for record in caplog.records].count(RESENDING)


def test_a_logged_in_clients_401_is_resent_once_after_its_hook(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    http.post(URL, status=401)
    http.post(URL, status=401)
    http.post(URL, json=DATA)  # answers only a third send, which must not happen

    with pytest.raises(RequestRefusedError) as raised:
        post(client)

    assert raised.value.status == 401
    assert [call.request.method for call in http.calls] == ["POST", "POST"]
    assert resends(caplog) == 1
    assert client._state.get(RequestSettings).session_hook is not NO_SESSION_HOOK


def test_a_logged_out_clients_401_is_sent_once(
    caplog: pytest.LogCaptureFixture, logged_out_client: Client, http: HttpMock
):
    http.post(URL, status=401)
    http.post(URL, json=DATA)  # answers only a second send, which must not happen

    with pytest.raises(RequestRefusedError) as raised:
        post(logged_out_client)

    assert raised.value.status == 401
    assert [call.request.method for call in http.calls] == ["POST"]
    assert resends(caplog) == 0
    assert logged_out_client._state.get(RequestSettings).session_hook is NO_SESSION_HOOK
