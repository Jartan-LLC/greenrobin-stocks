"""Requests that get no usable response: timeouts, transport errors, an undecodable body.

The suite mock raises the httpx2 exception a real transport would; the path raises its own
kind, with no status or body, naming the request and the httpx2 class, and chains nothing.
"""

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import request
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.request.support import (
    ACCOUNT_URL,
    REDACTED_ACCOUNT_URL,
    URL,
    assert_no_secret,
    assert_unchained,
)

pytestmark = pytest.mark.unit

TIMEOUTS = (httpx2.ConnectTimeout, httpx2.ReadTimeout, httpx2.WriteTimeout, httpx2.PoolTimeout)
CONNECTION_ERRORS = (
    httpx2.ConnectError("[Errno 111] Connection refused"),
    httpx2.ConnectError("[Errno -2] Name or service not known"),
    httpx2.RemoteProtocolError("Server disconnected without sending a response."),
    httpx2.ReadError("synthetic read error"),
)


def failing(
    client: Client, kind: type[RequestFailedError], method: Method = "GET", url: str = URL
) -> RequestFailedError:
    with pytest.raises(kind) as raised:
        client._run(request(client._state, method, url))
    assert type(raised.value) is kind
    assert (raised.value.status, raised.value.body) == (None, None)
    assert_unchained(raised.value)
    return raised.value


# AC-001-6: a timeout of any kind raises "timed out"


@pytest.mark.parametrize("timeout", TIMEOUTS, ids=lambda t: t.__name__)
@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "DELETE"])
def test_a_timeout_raises_timed_out_naming_the_request_and_the_timeout(
    client: Client, http: HttpMock, method: Method, timeout: type[httpx2.TimeoutException]
):
    http.add(method, URL, body=timeout("synthetic timeout"))

    exc = failing(client, RequestTimeoutError, method)

    assert str(exc) == f"Timed out: {method} {URL}: {timeout.__name__}"


# AC-001-6b: any other transport error raises "connection failed"


@pytest.mark.parametrize("error", CONNECTION_ERRORS, ids=lambda e: f"{type(e).__name__}-{e}")
def test_a_transport_error_raises_connection_failed_naming_the_request_and_the_error(
    client: Client, http: HttpMock, error: httpx2.TransportError
):
    http.get(URL, body=error)

    exc = failing(client, ConnectionFailedError)

    assert str(exc) == f"Connection failed: GET {URL}: {type(error).__name__}"


# OQ-3: an answer httpx2 can't decode raises "unexpected answer" with no status or body


@pytest.mark.parametrize("status", [200, 500])
def test_an_undecodable_body_raises_unexpected_without_status_or_body(
    client: Client, http: HttpMock, status: int
):
    http.get(URL, status=status, body=b"not gzip", headers={"Content-Encoding": "gzip"})

    exc = failing(client, UnexpectedResponseError)

    assert str(exc) == f"Unexpected answer: GET {URL}: DecodingError"


# AC-001-7 (both transport kinds): the message holds the redacted URL only


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (httpx2.ReadTimeout("synthetic"), RequestTimeoutError),
        (httpx2.ConnectError("synthetic"), ConnectionFailedError),
    ],
)
def test_a_transport_failure_message_holds_neither_ids_nor_query_nor_headers(
    client: Client,
    http: HttpMock,
    error: httpx2.TransportError,
    kind: type[RequestFailedError],
):
    http.get(ACCOUNT_URL, body=error)

    exc = failing(client, kind, url=ACCOUNT_URL)

    assert exc.url == REDACTED_ACCOUNT_URL
    assert_no_secret(exc)


# SD-4: anything else is not a request failure and reaches the caller as raised


def test_any_other_exception_propagates_as_the_same_object(client: Client, http: HttpMock):
    error = RuntimeError("synthetic programming error")
    http.get(URL, body=error)

    with pytest.raises(RuntimeError) as raised:
        client._run(request(client._state, "GET", URL))

    assert raised.value is error
