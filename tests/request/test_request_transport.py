"""Requests that get no usable response: timeouts, transport errors, an undecodable body.

The suite mock raises the httpx2 exception a real transport would; the path raises its own
kind, with no status or body, naming the request and saying in words what failed, and chains
nothing.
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
from greenrobin_stocks._request.attempt import _FAILURE_WORDS, _FAILURES
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.request.support import (
    ACCOUNT_URL,
    REDACTED_ACCOUNT_URL,
    URL,
    assert_no_secret,
    assert_unchained,
    fail_in_a_request_hook,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# What each timeout's message says ran out.
TIMEOUTS = {
    httpx2.ConnectTimeout: "the connection wasn't made within the timeout",
    httpx2.ReadTimeout: "no answer came within the timeout",
    httpx2.WriteTimeout: "the request wasn't sent within the timeout",
    httpx2.PoolTimeout: "no connection came free within the timeout",
    httpx2.TimeoutException: "a wait ran past the timeout",
}
# What each other transport error's message says failed.
CONNECTION_ERRORS = (
    (httpx2.ConnectError("[Errno 111] Connection refused"), "the connection couldn't be made"),
    (
        httpx2.ConnectError("[Errno -2] Name or service not known"),
        "the connection couldn't be made",
    ),
    (
        httpx2.RemoteProtocolError("Server disconnected without sending a response."),
        "the server broke HTTP or closed the connection without an answer",
    ),
    (httpx2.LocalProtocolError("synthetic"), "the request broke HTTP"),
    (httpx2.ProtocolError("synthetic"), "the exchange broke HTTP"),
    (httpx2.ReadError("synthetic read error"), "the connection broke while reading the answer"),
    (httpx2.WriteError("synthetic"), "the connection broke while sending the request"),
    (httpx2.CloseError("synthetic"), "the connection broke while closing"),
    (httpx2.NetworkError("synthetic"), "the connection broke"),
    (httpx2.ProxyError("synthetic"), "the proxy failed"),
    (httpx2.UnsupportedProtocol("synthetic"), "the URL's scheme isn't supported"),
    (httpx2.TransportError("synthetic"), "the transport failed"),
    (httpx2.TooManyRedirects("synthetic"), "too many redirects"),
)


def failing(
    client: Client, kind: type[RequestFailedError], method: Method = "GET", url: str = URL
) -> RequestFailedError:
    with pytest.raises(kind) as raised:
        run_routine(client, request(client._state, method, url))
    assert type(raised.value) is kind
    assert (raised.value.status, raised.value.body) == (None, None)
    assert_unchained(raised.value)
    return raised.value


# A timeout of any kind raises "timed out"


@pytest.mark.parametrize("timeout", TIMEOUTS, ids=lambda t: t.__name__)
@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "DELETE"])
def test_a_timeout_raises_timed_out_naming_the_request_and_the_timeout(
    client: Client, http: HttpMock, method: Method, timeout: type[httpx2.TimeoutException]
):
    http.add(method, URL, body=timeout("synthetic timeout"))

    exc = failing(client, RequestTimeoutError, method)

    assert str(exc) == f"timed out: {method} {URL}: {TIMEOUTS[timeout]}"


# Any other transport error raises "connection failed"


@pytest.mark.parametrize(
    ("error", "words"),
    CONNECTION_ERRORS,
    ids=lambda value: f"{type(value).__name__}-{value}" if isinstance(value, Exception) else "",
)
def test_a_transport_error_raises_connection_failed_naming_the_request_and_the_error(
    client: Client, http: HttpMock, error: httpx2.TransportError, words: str
):
    http.get(URL, body=error)

    exc = failing(client, ConnectionFailedError)

    assert str(exc) == f"connection failed: GET {URL}: {words}"


# Only a failure before the connection is made is marked unsent: nothing reached Robinhood


BEFORE_CONNECTION = (
    httpx2.ConnectError("[Errno 111] Connection refused"),
    httpx2.ConnectError("[Errno -2] Name or service not known"),
    httpx2.ConnectTimeout("synthetic timeout"),
    httpx2.PoolTimeout("synthetic timeout"),
)
AFTER_CONNECTION = (
    httpx2.WriteError("synthetic write error"),
    httpx2.WriteTimeout("synthetic timeout"),
    httpx2.ReadError("synthetic read error"),
    httpx2.ReadTimeout("synthetic timeout"),
    httpx2.RemoteProtocolError("Server disconnected without sending a response."),
)


@pytest.mark.parametrize(
    ("error", "before"),
    [(error, True) for error in BEFORE_CONNECTION] + [(error, False) for error in AFTER_CONNECTION],
    ids=lambda value: f"{type(value).__name__}-{value}" if isinstance(value, Exception) else "",
)
def test_only_a_failure_before_the_connection_is_marked_unsent(
    client: Client, http: HttpMock, error: httpx2.TransportError, before: bool
):
    http.post(URL, body=error)

    with pytest.raises(RequestFailedError) as raised:
        run_routine(client, request(client._state, "POST", URL))

    assert unsent(raised.value) is before


# A failure raised outside httpx2's transport call carries no request: mapped, not marked unsent


def test_a_connect_error_from_an_event_hook_is_mapped_but_not_marked_unsent(client: Client):
    # GIVEN a request hook that raises, which may run after a send, so nothing proves unsent
    fail_in_a_request_hook(client._state.http, httpx2.ConnectError("synthetic"), URL)

    with pytest.raises(ConnectionFailedError) as raised:
        run_routine(client, request(client._state, "POST", URL))

    assert str(raised.value) == f"connection failed: POST {URL}: the connection couldn't be made"
    assert not unsent(raised.value)
    assert_unchained(raised.value)


# An answer httpx2 can't decode raises "unexpected answer" with no status or body


@pytest.mark.parametrize("status", [200, 500])
def test_an_undecodable_body_raises_unexpected_without_status_or_body(
    client: Client, http: HttpMock, status: int
):
    http.get(URL, status=status, body=b"not gzip", headers={"Content-Encoding": "gzip"})

    exc = failing(client, UnexpectedResponseError)

    assert str(exc) == (
        f"unexpected answer: GET {URL}: the answer's content encoding can't be decoded; "
        f"{ANSWER_CLAUSE}"
    )


# Every mapped failure has words, so the lookup never runs out


@pytest.mark.parametrize("mapped", [raised for raised, _ in _FAILURES], ids=lambda c: c.__name__)
def test_every_mapped_failure_has_a_words_row(mapped: type[Exception]):
    assert any(issubclass(mapped, worded) for worded, _ in _FAILURE_WORDS)


# Both transport kinds: the message holds the redacted URL only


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


# Anything else is not a request failure and reaches the caller as raised


def test_any_other_exception_propagates_as_the_same_object(client: Client, http: HttpMock):
    error = RuntimeError("synthetic programming error")
    http.get(URL, body=error)

    with pytest.raises(RuntimeError) as raised:
        run_routine(client, request(client._state, "GET", URL))

    assert raised.value is error
