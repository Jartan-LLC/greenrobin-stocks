"""``authorized=False``: a request sent without ``Authorization``, on both clients.

Each case runs through the harness on a client logged in with the synthetic
``Authorization``; the caller-built case adds an httpx2 client whose default headers hold
another. Headers are read from the requests the suite mock received.
"""

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import Client
from greenrobin_stocks._core import DEFAULT_HEADERS, ClientState, Routine
from greenrobin_stocks._request import JSONValue, request
from greenrobin_stocks._request.attempt import build_request
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun, run_routine
from tests.request.support import (
    JSON_PAYLOAD,
    PLANTED_AUTHORIZATION,
    URL,
    caller_http,
    close_http,
    run_built,
)

pytestmark = pytest.mark.unit

LIBRARY_AGENT = f"greenrobin-stocks/{greenrobin_stocks.__version__}"
# The package headers a request carries as they are: Content-Type is httpx2's to set, and
# the library's own User-Agent replaces the package one and is checked on its own.
CARRIED = {
    name: value
    for name, value in DEFAULT_HEADERS.items()
    if name not in {"Content-Type", "User-Agent"}
}
COOKIE = ("synthetic-cookie", "cookie-Qp4Ns7")


def send_unauthorized(state: ClientState, method: Method) -> Routine[JSONValue | None]:
    body = JSON_PAYLOAD if method == "POST" else None
    return request(state, method, URL, json=body, hooked=False, authorized=False)


# Without Authorization, with every other header; the client's own stays for the next request


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_authorized_false_sends_no_authorization_and_leaves_the_clients_own(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, URL, json={"ok": True})
    http.get(URL, json={"ok": True})

    run_routine(client, send_unauthorized(client._state, method))
    run_routine(client, request(client._state, "GET", URL, hooked=False))

    stripped, later = (call.request for call in http.calls)
    assert "Authorization" not in stripped.headers
    for name, value in CARRIED.items():
        assert stripped.headers.get_list(name) == [value], name
    assert stripped.headers.get_list("User-Agent") == [LIBRARY_AGENT]
    assert client._state.headers()["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert later.headers.get_list("Authorization") == [SYNTHETIC_AUTHORIZATION]


def test_a_caller_built_clients_default_authorization_is_not_sent_either(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.post(URL, json={"ok": True})
    http_client = caller_http(harness_run.kind, headers={"Authorization": PLANTED_AUTHORIZATION})

    def make(state: ClientState) -> Routine[JSONValue | None]:
        return send_unauthorized(state, "POST")

    try:
        run_built(harness_run.kind, make, own=False, http_client=http_client)
    finally:
        close_http(http_client)

    (call,) = http.calls
    assert "Authorization" not in call.request.headers


def test_a_request_with_authorized_false_keeps_the_cookie(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    name, value = COOKIE
    harness_run.client._state.http.cookies.set(name, value, domain="api.robinhood.com")
    http.get(URL, json={"ok": True})

    run_routine(client, send_unauthorized(client._state, "GET"))

    assert http.calls[0].request.headers["Cookie"] == f"{name}={value}"


def test_the_retry_of_a_get_answered_429_goes_without_authorization_too(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, status=429, headers={"Retry-After": "1"})
    http.get(URL, json={"ok": True})

    assert run_routine(client, send_unauthorized(client._state, "GET")) == {"ok": True}

    assert harness_run.clock.waits == [1.0]
    assert len(http.calls) == 2
    for call in http.calls:
        assert "Authorization" not in call.request.headers


# The built request differs from the default one by its Authorization only


def built(request: httpx2.Request) -> tuple[object, ...]:
    headers = [(n, v) for n, v in request.headers.multi_items() if n.lower() != "authorization"]
    return (request.method, str(request.url), headers, request.read())


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_authorized_false_builds_the_default_request_without_its_authorization(
    client: Client, method: Method
):
    body = JSON_PAYLOAD if method == "POST" else None

    default = build_request(client._state, method, URL, params=None, json=body, data=None)
    stripped = build_request(
        client._state, method, URL, params=None, json=body, data=None, authorized=False
    )

    assert default.headers.get_list("Authorization") == [SYNTHETIC_AUTHORIZATION]
    assert "Authorization" not in stripped.headers
    assert built(stripped) == built(default)
