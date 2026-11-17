"""Clients and the interim path keep apart: headers, session changes and login state.

Interim only: this file imports the interim modules and holds nothing else, so CAP-023
deletes it whole when it deletes them.
"""

import httpx2
import pytest

import greenrobin_stocks.globals as interim
from greenrobin_stocks import profiles, request, sessions
from greenrobin_stocks._clients import Client
from greenrobin_stocks._core import (
    DEFAULT_HEADERS,
    LoginRequiredError,
    Routine,
    requires_login,
    send,
    set_logged_in,
)
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

URL = f"{API}/sample/"
AUTHORIZATION = "Bearer synthetic-token"


class SampleClient(Client):
    def fetch(self) -> httpx2.Response:
        def get() -> Routine[httpx2.Response]:
            built = self._state.http.build_request("GET", URL, headers=self._state.headers())
            return (yield from send(built))

        return self._run(get())

    @requires_login
    def guarded(self) -> str:
        return "ran"


def test_the_default_package_headers_are_the_interim_sessions():
    for name, value in DEFAULT_HEADERS.items():
        assert interim.SESSION.headers[name] == value
    assert dict(Client()._state.headers()) == {
        name.lower(): value for name, value in DEFAULT_HEADERS.items()
    }


def test_a_clients_header_change_leaves_the_interim_session_and_unported_requests_unchanged(
    http: HttpMock,
):
    http.get(URL, json={})
    session_before = interim.SESSION.headers.copy()
    client = SampleClient()

    client._state.set_header("Authorization", AUTHORIZATION)
    request.request_get(URL)

    assert interim.SESSION.headers == session_before
    [call] = http.calls
    assert "Authorization" not in call.request.headers


def test_update_session_reaches_no_client(http: HttpMock):
    http.get(URL, json={})
    client = SampleClient()

    sessions.update_session("Authorization", AUTHORIZATION)
    client.fetch()

    assert interim.SESSION.headers["Authorization"] == AUTHORIZATION
    assert "Authorization" not in client._state.headers()
    [call] = http.calls
    assert "Authorization" not in call.request.headers


def test_the_interim_flag_leaves_a_clients_guard_raising(logged_in: None):
    assert interim.LOGGED_IN

    with pytest.raises(LoginRequiredError, match="guarded can only be called when logged in"):
        SampleClient().guarded()


def test_a_logged_in_client_leaves_the_interim_guard_raising():
    client = SampleClient()
    set_logged_in(client._state, True)

    assert client.guarded() == "ran"
    assert not interim.LOGGED_IN
    with pytest.raises(Exception, match="load_basic_profile can only be called when logged in"):
        profiles.load_basic_profile()
