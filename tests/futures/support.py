"""Shared checks for the futures tests: how a request fails, what was sent, what is raised."""

import logging
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.docstring_raises import raised

# How a request can fail: an HTTP error, a timeout, a transport error or a
# malformed body. No status the request path retries.
FAILURES: list[Any] = [
    pytest.param(({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError), id="500"),
    pytest.param(
        ({"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError), id="timeout"
    ),
    pytest.param(({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError), id="connect"),
    pytest.param(({"body": "not json"}, UnexpectedResponseError), id="not-json"),
]
# Each failure: the mock's reply, and the request path's class the call raises.
Failure = tuple[dict[str, Any], type[RequestFailedError]]


def on_client(call: Callable[[Client], object]) -> Callable[[Client], object]:
    """Return ``call`` as is: a case's call on its client, so a lambda's parameter is typed."""
    return call


def sent_requests(http: HttpMock) -> list[tuple[str, str]]:
    """Every request sent, as its method and its URL without the query, in order."""
    return [
        (call.request.method, str(call.request.url).split("?", maxsplit=1)[0])
        for call in http.calls
    ]


def sent_query(http: HttpMock, index: int = -1) -> dict[str, str]:
    """The query of one sent request, the last by default."""
    return dict(http.calls[index].request.url.params)


def sent_header(http: HttpMock, name: str) -> list[str | None]:
    """The value of the header ``name`` on every request sent, ``None`` where absent."""
    return [call.request.headers.get(name) for call in http.calls]


def check_raises_exactly(
    function: Callable[..., object], expected: set[type[BaseException]]
) -> None:
    """Fail unless ``function``'s ``Raises:`` section names exactly the ``expected`` exceptions.

    Raises:
        AssertionError: The section names an exception not expected, or leaves one out; the
            message names the function and each differing exception.
    """
    found = raised(function)
    extra = sorted(error.__name__ for error in found - expected)
    missing = sorted(error.__name__ for error in expected - found)
    message = f"{function.__qualname__} Raises: extra {extra}, missing {missing}"
    assert (extra, missing) == ([], []), message


def watch_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture the package's records at every level, so their absence means something."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


def assert_not_logged_instead(caplog: pytest.LogCaptureFixture) -> None:
    """No futures record, and no package record at WARNING or above: raised, not logged."""
    package = [r for r in caplog.records if r.name.startswith("greenrobin_stocks")]
    assert [r for r in package if r.name.startswith("greenrobin_stocks._futures")] == []
    assert [r for r in package if r.levelno >= logging.WARNING] == []
