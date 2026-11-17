"""A POST, PATCH or DELETE is sent once whatever happens but a 401; a GET is never resent on a failure.

Each case scripts one failure on the suite mock and counts the requests it received.
"""

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
)
from greenrobin_stocks._request import request
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import JSON_PAYLOAD, REFUSAL, URL

pytestmark = pytest.mark.unit

TRANSPORT_FAILURES: tuple[tuple[type[httpx2.TransportError], type[RequestFailedError]], ...] = (
    (httpx2.ConnectTimeout, RequestTimeoutError),
    (httpx2.ReadTimeout, RequestTimeoutError),
    (httpx2.WriteTimeout, RequestTimeoutError),
    (httpx2.PoolTimeout, RequestTimeoutError),
    (httpx2.ConnectError, ConnectionFailedError),
    (httpx2.ReadError, ConnectionFailedError),
    (httpx2.RemoteProtocolError, ConnectionFailedError),
)
REFUSALS = (400, 403, 404, 409, 429, 500, 502, 503, 504)
SENT_ONCE: tuple[Method, ...] = ("POST", "PATCH", "DELETE")


def send(client: Client, method: Method) -> None:
    body = JSON_PAYLOAD if method in {"POST", "PATCH"} else None
    client._run(request(client._state, method, URL, json=body))


# AC-001-3, AC-001-3c: a timeout or transport error raises its kind after one request


@pytest.mark.parametrize(("failure", "kind"), TRANSPORT_FAILURES, ids=lambda f: f.__name__)
@pytest.mark.parametrize("method", SENT_ONCE)
def test_a_post_patch_or_delete_whose_transport_fails_is_sent_once(
    client: Client,
    http: HttpMock,
    method: Method,
    failure: type[httpx2.TransportError],
    kind: type[RequestFailedError],
):
    http.add(method, URL, body=failure("synthetic transport failure"))

    with pytest.raises(kind) as raised:
        send(client, method)

    assert type(raised.value) is kind
    assert len(http.calls) == 1


# AC-001-3b, AC-001-3c: any status but 401 raises after one request, 429 and 503 included


@pytest.mark.parametrize("status", REFUSALS)
@pytest.mark.parametrize("method", SENT_ONCE)
def test_a_post_patch_or_delete_answered_any_status_but_401_is_sent_once(
    harness_run: HarnessRun, client: Client, http: HttpMock, method: Method, status: int
):
    http.add(method, URL, status=status, json=REFUSAL)
    kind = RetryLaterError if status in {429, 503} else RequestRefusedError

    with pytest.raises(RequestRefusedError) as raised:
        send(client, method)

    assert type(raised.value) is kind
    assert (raised.value.status, raised.value.body) == (status, REFUSAL)
    assert len(http.calls) == 1
    assert harness_run.clock.waits == []


# AC-001-3d: a GET isn't sent again after a transport failure or a 500, 502 or 504


@pytest.mark.parametrize(("failure", "kind"), TRANSPORT_FAILURES, ids=lambda f: f.__name__)
def test_a_get_whose_transport_fails_is_sent_once(
    client: Client,
    http: HttpMock,
    failure: type[httpx2.TransportError],
    kind: type[RequestFailedError],
):
    http.get(URL, body=failure("synthetic transport failure"))

    with pytest.raises(kind):
        send(client, "GET")

    assert len(http.calls) == 1


@pytest.mark.parametrize("status", [500, 502, 504])
def test_a_get_answered_a_server_error_other_than_503_is_sent_once(
    client: Client, http: HttpMock, status: int
):
    http.get(URL, status=status, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        send(client, "GET")

    assert type(raised.value) is RequestRefusedError
    assert len(http.calls) == 1
