"""A request's own headers: sent beside the package headers, on every send it makes.

Headers are read from the requests the suite mock received.
"""

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import Client
from greenrobin_stocks._core import DEFAULT_HEADERS
from greenrobin_stocks._request import install_session_hook, paginate, request
from greenrobin_stocks._request.attempt import build_request
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun, run_routine
from tests.request.support import (
    API,
    JSON_PAYLOAD,
    RENEWED_AUTHORIZATION,
    URL,
    RecordingHook,
    renew,
)

pytestmark = pytest.mark.unit

PROTECTED = {"Rh-Contract-Protected": "true"}
LIBRARY_AGENT = f"greenrobin-stocks/{greenrobin_stocks.__version__}"
# The package headers a request carries as they are: Content-Type is httpx2's to set.
CARRIED = {
    name: value
    for name, value in DEFAULT_HEADERS.items()
    if name not in {"Content-Type", "User-Agent"}
}


def assert_carries_protected(sent: httpx2.Request) -> None:
    assert sent.headers.get_list("Rh-Contract-Protected") == ["true"]


# A GET and a POST carry the extra header with the package headers and the library User-Agent


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_request_carries_its_own_header_beside_the_package_headers(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, URL, json={"ok": True})
    body = JSON_PAYLOAD if method == "POST" else None

    run_routine(client, request(client._state, method, URL, json=body, headers=PROTECTED))

    sent = http.calls[0].request
    assert_carries_protected(sent)
    for name, value in CARRIED.items():
        assert sent.headers.get_list(name) == [value], name
    assert sent.headers.get_list("Authorization") == [SYNTHETIC_AUTHORIZATION]
    assert sent.headers.get_list("User-Agent") == [LIBRARY_AGENT]


def test_a_post_keeps_its_bodys_content_type_beside_its_own_header(client: Client, http: HttpMock):
    http.post(URL, json={"ok": True})

    run_routine(client, request(client._state, "POST", URL, json=JSON_PAYLOAD, headers=PROTECTED))

    sent = http.calls[0].request
    assert_carries_protected(sent)
    assert sent.headers.get_list("Content-Type") == ["application/json"]


# A per-request value replaces a package header of the same name


@pytest.mark.parametrize("name", ["X-Robinhood-API-Version", "x-robinhood-api-version"])
def test_a_per_request_value_replaces_the_package_header_of_that_name(
    client: Client, http: HttpMock, name: str
):
    http.get(URL, json={"ok": True})

    run_routine(client, request(client._state, "GET", URL, headers={name: "9.9.9"}))

    assert http.calls[0].request.headers.get_list("X-Robinhood-API-Version") == ["9.9.9"]


def test_a_per_request_header_leaves_the_clients_headers_unchanged(client: Client, http: HttpMock):
    http.get(URL, json={"ok": True})
    before = client._state.headers()

    run_routine(
        client, request(client._state, "GET", URL, headers={"X-Robinhood-API-Version": "9"})
    )
    run_routine(client, request(client._state, "GET", URL))

    assert client._state.headers() == before
    later = http.calls[1].request
    assert "Rh-Contract-Protected" not in later.headers
    assert later.headers["X-Robinhood-API-Version"] == DEFAULT_HEADERS["X-Robinhood-API-Version"]


# Authorization and User-Agent, in any letter case, are refused and nothing is sent


REFUSED = [
    "Authorization",
    "authorization",
    "AUTHORIZATION",
    "User-Agent",
    "user-agent",
    "uSeR-aGeNt",
]


@pytest.mark.parametrize("name", REFUSED)
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_header_naming_authorization_or_user_agent_is_refused_before_sending(
    client: Client, http: HttpMock, method: Method, name: str
):
    http.add(method, URL, json={"ok": True})

    with pytest.raises(ValueError, match=f"may not set {name}") as raised:
        run_routine(
            client, request(client._state, method, URL, headers={**PROTECTED, name: "planted"})
        )

    assert "planted" not in str(raised.value)
    assert http.calls == []


def test_a_refused_header_is_refused_on_a_paginated_read(client: Client, http: HttpMock):
    http.get(URL, json={"results": [], "next": None})

    with pytest.raises(ValueError, match="may not set Authorization"):
        run_routine(client, paginate(client._state, URL, headers={"Authorization": "planted"}))

    assert http.calls == []


# The header is on every send of the logical request


def test_the_header_is_on_the_retry_of_a_get_answered_429(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, status=429, headers={"Retry-After": "1"})
    http.get(URL, json={"ok": True})

    assert run_routine(client, request(client._state, "GET", URL, headers=PROTECTED)) == {
        "ok": True
    }

    assert harness_run.clock.waits == [1.0]
    assert len(http.calls) == 2
    for call in http.calls:
        assert_carries_protected(call.request)


def test_the_header_is_on_the_resend_after_a_401_to_a_hooked_request(
    client: Client, http: HttpMock
):
    http.post(URL, status=401, json={"detail": "expired"})
    http.post(URL, status=201, json={"id": "synthetic-order"})
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))

    result = run_routine(
        client, request(client._state, "POST", URL, json=JSON_PAYLOAD, headers=PROTECTED)
    )

    assert result == {"id": "synthetic-order"}
    first, resent = (call.request for call in http.calls)
    assert resent.headers["Authorization"] == RENEWED_AUTHORIZATION
    for sent in (first, resent):
        assert_carries_protected(sent)
        assert sent.headers.get_list("User-Agent") == [LIBRARY_AGENT]


def test_the_header_is_on_every_page_a_paginated_read_reads(client: Client, http: HttpMock):
    first, second, third = (f"{API}/protected-pages/{n}/" for n in (1, 2, 3))
    http.get(first, query={"symbol": "ES"}, json={"results": [1], "next": second})
    http.get(second, json={"results": [2], "next": third})
    http.get(third, json={"results": [3], "next": None})

    items = run_routine(
        client, paginate(client._state, first, params={"symbol": "ES"}, headers=PROTECTED)
    )

    assert items == [1, 2, 3]
    assert [call.request.url.path for call in http.calls] == [
        "/protected-pages/1/",
        "/protected-pages/2/",
        "/protected-pages/3/",
    ]
    for call in http.calls:
        assert_carries_protected(call.request)


# With headers=None, the request is the one built without the argument: no added header


def built(request: httpx2.Request) -> tuple[object, ...]:
    return (request.method, str(request.url), request.headers.multi_items(), request.read())


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_headers_none_builds_the_request_built_without_them(client: Client, method: Method):
    body = JSON_PAYLOAD if method == "POST" else None
    params = {"symbol": "AAPL"}

    omitted = build_request(client._state, method, URL, params=params, json=body, data=None)
    given = build_request(
        client._state, method, URL, params=params, json=body, data=None, headers=None
    )

    assert built(given) == built(omitted)
    assert "Rh-Contract-Protected" not in given.headers
    assert given.headers.get_list("User-Agent") == [LIBRARY_AGENT]
