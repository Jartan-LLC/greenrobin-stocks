"""Each request's own ``Content-Type``, and the library ``User-Agent`` on every request.

Headers are read from the requests the suite mock received.
"""

import asyncio
import importlib.metadata
import json
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import cast
from urllib.parse import parse_qsl

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine, run_async, run_sync
from greenrobin_stocks._request import read_document, request, useragent
from tests.conftest import HttpMock
from tests.harness import HarnessRun, run_routine
from tests.request.support import (
    DOCUMENT,
    JSON_PAYLOAD,
    KIND_COUNT,
    OTHER_HOST,
    URL,
    caller_http,
    close_http,
    every_kind,
    get,
    register_every_kind,
    run_built,
)

pytestmark = pytest.mark.unit

JSON_TYPE = "application/json"
FORM_TYPE = "application/x-www-form-urlencoded"
FORM = {"amount": "1.00", "direction": "deposit"}
LIBRARY_AGENT = f"greenrobin-stocks/{greenrobin_stocks.__version__}"
JSON_URL = f"{URL}json/"
FORM_URL = f"{URL}form/"


def content_type(request: httpx2.Request) -> str | None:
    return request.headers.get("content-type")


def post_json(state: ClientState) -> Routine[object]:
    return request(state, "POST", JSON_URL, json=JSON_PAYLOAD)


def post_form(state: ClientState) -> Routine[object]:
    return request(state, "POST", FORM_URL, data=FORM)


def assert_json(request: httpx2.Request) -> None:
    assert content_type(request) == JSON_TYPE
    assert json.loads(request.content) == JSON_PAYLOAD


def assert_form(request: httpx2.Request) -> None:
    assert content_type(request) == FORM_TYPE
    assert dict(parse_qsl(request.content.decode())) == FORM


# The body's own type, whatever was sent before


def test_a_json_post_is_labelled_json(client: Client, http: HttpMock):
    http.post(JSON_URL, json={})

    run_routine(client, post_json(client._state))

    assert_json(http.calls[0].request)


def test_a_form_post_is_labelled_form_first_and_after_a_json_post(client: Client, http: HttpMock):
    http.post(FORM_URL, json={})
    http.post(JSON_URL, json={})

    run_routine(client, post_form(client._state))
    run_routine(client, post_json(client._state))
    run_routine(client, post_form(client._state))

    first, between, last = (call.request for call in http.calls)
    assert_form(first)
    assert_json(between)
    assert_form(last)


def test_a_json_post_then_a_get_then_a_form_post_each_carry_their_own(
    client: Client, http: HttpMock
):
    http.post(JSON_URL, json={})
    http.get(URL, json={})
    http.post(FORM_URL, json={})

    run_routine(client, post_json(client._state))
    run_routine(client, request(client._state, "GET", URL))
    run_routine(client, post_form(client._state))

    json_post, read, form_post = (call.request for call in http.calls)
    assert_json(json_post)
    assert content_type(read) is None
    assert_form(form_post)


# A request without a body carries no Content-Type


def test_bodyless_requests_carry_no_content_type(client: Client, http: HttpMock):
    http.get(URL, json={})
    http.delete(URL, json={})
    http.get(DOCUMENT, body=b"%PDF")
    http.post(URL, json={})

    run_routine(client, request(client._state, "GET", URL))
    run_routine(client, request(client._state, "DELETE", URL))
    run_routine(client, read_document(client._state, DOCUMENT))
    run_routine(client, request(client._state, "POST", URL))

    assert [content_type(call.request) for call in http.calls] == [None] * 4


# A JSON and a form POST in flight together each carry their own type


def barrier_handler(http: HttpMock) -> Callable[[httpx2.Request], httpx2.Response]:
    barrier = threading.Barrier(2)

    def handle(request: httpx2.Request) -> httpx2.Response:
        barrier.wait(5)  # both requests are in flight before either is answered
        return http.handle(request)

    return handle


def async_barrier_handler(http: HttpMock) -> Callable[..., object]:
    barrier = asyncio.Barrier(2)

    async def handle(request: httpx2.Request) -> httpx2.Response:
        await asyncio.wait_for(barrier.wait(), 5)
        return http.handle(request)

    return handle


def test_concurrent_json_and_form_posts_on_one_client_from_two_threads(http: HttpMock):
    http.post(JSON_URL, json={})
    http.post(FORM_URL, json={})
    transport = httpx2.MockTransport(barrier_handler(http))

    with (
        httpx2.Client(transport=transport) as caller,
        Client(http_client=caller) as client,
        ThreadPoolExecutor(2) as pool,
    ):
        futures = [
            pool.submit(run_sync, client._state, make(client._state))
            for make in (post_json, post_form)
        ]
        for future in futures:
            future.result()

    by_url = {str(call.request.url): call.request for call in http.calls}
    assert_json(by_url[JSON_URL])
    assert_form(by_url[FORM_URL])


def test_concurrent_json_and_form_posts_on_one_async_client_from_two_tasks(http: HttpMock):
    http.post(JSON_URL, json={})
    http.post(FORM_URL, json={})
    transport = httpx2.MockTransport(
        cast("Callable[[httpx2.Request], httpx2.Response]", async_barrier_handler(http))
    )

    async def scenario() -> None:
        async with (
            httpx2.AsyncClient(transport=transport) as caller,
            AsyncClient(http_client=caller) as client,
        ):
            await asyncio.gather(
                run_async(client._state, post_json(client._state)),
                run_async(client._state, post_form(client._state)),
            )

    asyncio.run(scenario())

    by_url = {str(call.request.url): call.request for call in http.calls}
    assert_json(by_url[JSON_URL])
    assert_form(by_url[FORM_URL])


# One User-Agent, the library's, on every request kind


def test_every_request_kind_carries_one_library_user_agent(client: Client, http: HttpMock):
    register_every_kind(http)

    run_routine(client, every_kind(client._state))

    assert [call.request.headers.get_list("user-agent") for call in http.calls] == [
        [LIBRARY_AGENT]
    ] * KIND_COUNT


def test_the_library_user_agent_carries_the_installed_version():
    assert useragent.USER_AGENT == LIBRARY_AGENT
    assert importlib.metadata.version("greenrobin-stocks") == greenrobin_stocks.__version__


# A caller-built client's User-Agent gives way, and its headers stay as they were


@pytest.mark.parametrize(
    "headers", [None, {"User-Agent": "caller/1"}, {"user-agent": "caller/1"}], ids=repr
)
def test_a_caller_built_clients_user_agent_is_replaced_and_left_unchanged(
    harness_run: HarnessRun, client: Client, http: HttpMock, headers: dict[str, str] | None
):
    http.get(URL, json={})
    caller = caller_http(harness_run.kind, headers=headers)
    before = caller.headers.copy()
    try:
        run_built(harness_run.kind, get(), own=False, http_client=caller)
        assert caller.headers == before
    finally:
        close_http(caller)

    assert http.calls[0].request.headers.get_list("user-agent") == [LIBRARY_AGENT]


# A redirect hop carries the library's User-Agent too


@pytest.mark.parametrize("follows", ["harness", "caller-built"])
def test_a_redirect_hop_carries_the_library_user_agent(
    harness_run: HarnessRun, client: Client, http: HttpMock, follows: str
):
    target = f"{OTHER_HOST}/moved/"
    http.get(URL, status=302, headers={"Location": target})
    http.get(target, json={})

    if follows == "harness":
        run_routine(client, request(client._state, "GET", URL))
    else:
        run_built(harness_run.kind, get(), own=False)

    assert [str(call.request.url) for call in http.calls] == [URL, target]
    assert [call.request.headers.get_list("user-agent") for call in http.calls] == [
        [LIBRARY_AGENT]
    ] * 2


# The fallback: without distribution metadata, the product name alone


def test_without_distribution_metadata_the_user_agent_is_the_product_name(
    monkeypatch: pytest.MonkeyPatch,
):
    def missing(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(useragent, "version", missing)

    assert useragent.library_user_agent() == "greenrobin-stocks"
