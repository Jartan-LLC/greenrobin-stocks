"""Document reads: the body's bytes, undecoded, or the same failures as any request."""

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
)
from greenrobin_stocks._request import read_document
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.request.support import PDF, REFUSAL, SAID, URL, assert_unchained

pytestmark = pytest.mark.unit


# A document read returns exactly the bytes answered


@pytest.mark.parametrize(
    "body", [PDF, b"", b'{"looks": "like JSON"}'], ids=["pdf", "empty", "json-looking"]
)
def test_a_document_read_returns_the_body_bytes_undecoded(
    client: Client, http: HttpMock, body: bytes
):
    http.get(URL, query={"format": "pdf"}, body=body, headers={"Content-Type": "application/pdf"})

    result = run_routine(client, read_document(client._state, URL, params={"format": "pdf"}))

    assert result == body
    assert type(result) is bytes


# A refused, timed-out or unconnected document read raises the same kind


def test_a_refused_document_read_raises_refused_with_status_and_body(
    client: Client, http: HttpMock
):
    http.get(URL, status=404, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, read_document(client._state, URL))

    assert (raised.value.status, raised.value.body) == (404, REFUSAL)
    assert str(raised.value) == f"Robinhood refused: GET {URL}, status 404{SAID}"
    assert_unchained(raised.value)


@pytest.mark.parametrize(
    ("error", "kind", "words"),
    [
        (httpx2.ReadTimeout("synthetic"), RequestTimeoutError, "no answer came within the timeout"),
        (
            httpx2.ConnectError("synthetic"),
            ConnectionFailedError,
            "the connection couldn't be made",
        ),
    ],
)
def test_a_document_read_without_a_response_raises_its_kind(
    client: Client,
    http: HttpMock,
    error: httpx2.TransportError,
    kind: type[RequestFailedError],
    words: str,
):
    http.get(URL, body=error)

    with pytest.raises(kind) as raised:
        run_routine(client, read_document(client._state, URL))

    assert (raised.value.status, raised.value.body) == (None, None)
    assert str(raised.value).endswith(f"GET {URL}: {words}")
    assert_unchained(raised.value)
