"""The suite's httpx2 mock: how it matches, answers and records, and how it fails a test.

These tests use plain httpx2 clients and import no interim module.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest

from tests.conftest import API, Call, HttpMock, fail_on_unmatched, posts, sent

pytestmark = pytest.mark.unit

URL = f"{API}/things/"
OTHER = f"{API}/other/"

# Built when this module is imported, before any test's mock is installed.
EARLY_CLIENT = httpx2.Client()


def unmocked_failure(http: HttpMock) -> str:
    """The failure ``fail_on_unmatched`` reports; the records are cleared after."""
    with pytest.raises(pytest.fail.Exception) as failure:
        fail_on_unmatched(http)
    http.reset()
    return str(failure.value)


# Matching


def test_a_registration_matches_its_method_and_url_whatever_the_query(http: HttpMock):
    http.get(URL, json={"x": 1})

    with httpx2.Client() as client:
        assert client.get(URL).json() == {"x": 1}
        assert client.get(f"{URL}?a=1").json() == {"x": 1}
        with pytest.raises(httpx2.ConnectError):
            client.post(URL)
        with pytest.raises(httpx2.ConnectError):
            client.get(OTHER)

    assert unmocked_failure(http) == f"unmocked request(s): POST {URL}, GET {OTHER}"


def test_a_query_registration_matches_only_that_exact_query(http: HttpMock):
    http.get(URL, query={"a": "1", "n": 2}, json={"x": 1})

    with httpx2.Client() as client:
        assert client.get(f"{URL}?n=2&a=1").json() == {"x": 1}
        for query in ("", "?a=1", "?a=1&n=2&b=3", "?a=1&n=2&b="):
            with pytest.raises(httpx2.ConnectError):
                client.get(f"{URL}{query}")

    assert len(http.unmatched()) == 4
    http.reset()


def test_an_empty_query_registration_matches_only_no_query(http: HttpMock):
    http.get(URL, query={}, json={"x": 1})

    with httpx2.Client() as client:
        assert client.get(URL).json() == {"x": 1}
        with pytest.raises(httpx2.ConnectError):
            client.get(f"{URL}?a=1")

    http.reset()


def test_a_query_in_the_registered_url_matches_only_that_query(http: HttpMock):
    http.delete(f"{URL}?a=1", status=204)

    with httpx2.Client() as client:
        assert client.delete(f"{URL}?a=1").status_code == 204
        with pytest.raises(httpx2.ConnectError):
            client.delete(URL)

    http.reset()


def test_several_matches_answer_in_registration_order_and_the_last_repeats(http: HttpMock):
    http.get(URL, json=1)
    http.get(URL, json=2)
    http.get(URL, json=3)

    with httpx2.Client() as client:
        assert [client.get(URL).json() for _ in range(5)] == [1, 2, 3, 3, 3]


# Replies


def test_a_json_reply_carries_its_status_and_headers(http: HttpMock):
    http.post(URL, status=201, json={"x": None}, headers={"X-Id": "7"})

    response = httpx2.post(URL)

    assert response.status_code == 201
    assert response.json() == {"x": None}
    assert response.headers["Content-Type"] == "application/json"
    assert response.headers["X-Id"] == "7"


@pytest.mark.parametrize("body", ["<html>text</html>", b"<html>text</html>"], ids=["str", "bytes"])
def test_a_raw_body_reply_is_sent_as_given(body: str | bytes, http: HttpMock):
    http.get(URL, status=404, body=body)

    response = httpx2.get(URL)

    assert response.status_code == 404
    assert response.content == b"<html>text</html>"
    assert response.headers["Content-Type"] == "text/plain"


def test_a_reply_without_a_body_is_empty(http: HttpMock):
    http.delete(URL, status=204)

    assert httpx2.delete(URL).content == b""


def test_an_exception_body_is_raised_as_the_transports_and_recorded(http: HttpMock):
    error = httpx2.ReadTimeout("too slow")
    http.get(URL, body=error)

    with pytest.raises(httpx2.ReadTimeout, match="too slow"):
        httpx2.get(URL)

    [call] = http.calls
    assert call.response is error
    assert http.unmatched() == []


# Records


def test_each_record_is_the_request_as_sent_with_its_reply(http: HttpMock):
    http.post(URL, json={"ok": True})

    with httpx2.Client(headers={"X-Client": "c"}) as client:
        client.post(f"{URL}?a=1", content=b"k=v", headers={"Content-Type": "text/x"})

    [call] = http.calls
    assert isinstance(call, Call)
    assert isinstance(call.request, httpx2.Request)
    assert call.request.method == "POST"
    assert call.request.url == f"{URL}?a=1"
    assert call.request.content == b"k=v"
    assert call.request.headers["X-Client"] == "c"
    assert call.request.headers["Content-Type"] == "text/x"
    assert isinstance(call.response, httpx2.Response)
    assert call.response.json() == {"ok": True}


def test_handle_answers_as_a_mock_transport_handler(http: HttpMock):
    http.get(URL, json={"x": 1})

    with httpx2.Client(transport=httpx2.MockTransport(http.handle)) as client:
        assert client.get(URL).json() == {"x": 1}

    assert [c.request.url for c in http.calls] == [URL]


def test_sent_and_posts_decode_json_form_and_empty_bodies(http: HttpMock):
    http.post(URL, json={})
    http.get(URL, json={})

    with httpx2.Client() as client:
        client.post(URL, json={"a": [1, None]})
        client.post(URL, content="a=1&b=x+y")
        client.post(URL)
        client.get(URL)

    assert posts(http) == [
        ("POST", URL, {"a": [1, None]}),
        ("POST", URL, {"a": "1", "b": "x y"}),
        ("POST", URL, None),
    ]
    assert sent(http.calls[-1]) == ("GET", URL, None)


# Coverage: every client on a default transport is mocked


def test_a_client_built_before_the_mock_was_installed_is_mocked(http: HttpMock):
    http.get(URL, json={"x": 1})

    assert EARLY_CLIENT.get(URL).json() == {"x": 1}


def test_the_top_level_functions_are_mocked(http: HttpMock):
    http.post(URL, json={"x": 1})

    assert httpx2.post(URL, json={}).json() == {"x": 1}


def test_an_async_client_is_mocked(http: HttpMock):
    http.get(URL, json={"x": 1})

    async def fetch() -> object:
        async with httpx2.AsyncClient() as client:
            return (await client.get(URL)).json()

    assert asyncio.run(fetch()) == {"x": 1}


def test_requests_from_several_threads_are_all_answered_and_recorded(http: HttpMock):
    http.get(URL, json={"x": 1})

    def fetch(i: int) -> object:
        return client.get(f"{URL}?i={i}").json()

    with httpx2.Client() as client, ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(fetch, range(40)))

    assert replies == [{"x": 1}] * 40
    assert sorted(str(c.request.url) for c in http.calls) == sorted(
        f"{URL}?i={i}" for i in range(40)
    )


# Unmocked requests fail the test


def test_an_unmocked_sync_request_raises_connect_error_and_fails_the_test(http: HttpMock):
    with pytest.raises(httpx2.ConnectError, match=f"unmocked request: GET {URL}"):
        httpx2.get(URL)

    assert http.unmatched() == [f"GET {URL}"]
    assert unmocked_failure(http) == f"unmocked request(s): GET {URL}"


def test_an_unmocked_async_request_raises_connect_error_and_fails_the_test(http: HttpMock):
    async def fetch() -> None:
        async with httpx2.AsyncClient() as client:
            await client.post(URL)

    with pytest.raises(httpx2.ConnectError, match=f"unmocked request: POST {URL}"):
        asyncio.run(fetch())

    assert unmocked_failure(http) == f"unmocked request(s): POST {URL}"


@pytest.mark.parametrize("kind", ["sync", "async"])
def test_an_unmocked_request_the_code_catches_still_fails_the_test(kind: str, http: HttpMock):
    async def fetch() -> None:
        async with httpx2.AsyncClient() as client:
            await client.get(URL)

    try:
        if kind == "sync":
            httpx2.get(URL)
        else:
            asyncio.run(fetch())
    except httpx2.HTTPError:
        pass

    assert unmocked_failure(http) == f"unmocked request(s): GET {URL}"


def test_fail_on_unmatched_names_every_unmatched_request_in_order(http: HttpMock):
    http.get(URL, json={})
    with httpx2.Client() as client:
        with pytest.raises(httpx2.ConnectError):
            client.delete(OTHER)
        client.get(URL)
        with pytest.raises(httpx2.ConnectError):
            client.put(URL)

    assert unmocked_failure(http) == f"unmocked request(s): DELETE {OTHER}, PUT {URL}"


def test_fail_on_unmatched_passes_when_every_request_was_answered(http: HttpMock):
    http.get(URL, json={})

    httpx2.get(URL)

    fail_on_unmatched(http)


def test_reset_forgets_registrations_and_records(http: HttpMock):
    http.get(URL, json={})
    httpx2.get(URL)

    http.reset()

    assert http.calls == []
    with pytest.raises(httpx2.ConnectError):
        httpx2.get(URL)
    http.reset()
