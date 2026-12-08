"""``Client`` and ``AsyncClient`` through sample methods, as an area method will use them.

A sample method builds its request with the state's httpx2 client and the state's headers,
and sends it through the client's routine runner. Requests reach the suite mock or a
caller-built ``MockTransport``; every header value is synthetic.
"""

import asyncio
import copy
import importlib.util
import inspect
import pickle
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _request
from greenrobin_stocks._clients import SLOTS, AsyncClient, Client
from greenrobin_stocks._core import (
    DEFAULT_HEADERS,
    OMITTED,
    ClientState,
    LoginRequiredError,
    Routine,
    requires_login,
    send,
    set_logged_in,
)
from greenrobin_stocks._request import RequestSettings
from tests.conftest import API, HttpMock, fail_on_unmatched
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

URL = f"{API}/sample/"
AUTHORIZATION = "Bearer synthetic-token"


def get(state: ClientState, url: str) -> Routine[httpx2.Response]:
    request = state.http.build_request("GET", url, headers=state.headers())
    return (yield from send(request))


class SampleClient(Client):
    def fetch(self, url: str = URL) -> httpx2.Response:
        return self._run(get(self._state, url))

    @requires_login
    def guarded(self, url: str) -> int:
        return self._run(get(self._state, url)).status_code


class AsyncSampleClient(AsyncClient):
    async def fetch(self, url: str = URL) -> httpx2.Response:
        return await self._run(get(self._state, url))

    @requires_login
    async def guarded(self, url: str) -> int:
        return (await self._run(get(self._state, url))).status_code


AnyClient = SampleClient | AsyncSampleClient
Build = Callable[[], AnyClient]


def fetch(client: AnyClient, url: str = URL) -> httpx2.Response:
    if isinstance(client, SampleClient):
        return client.fetch(url)
    return asyncio.run(client.fetch(url))


def answering(response: Callable[[httpx2.Request], httpx2.Response]) -> httpx2.MockTransport:
    return httpx2.MockTransport(response)


def echo(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json={"path": request.url.path})


# An own httpx2 client with the default package headers


@pytest.mark.parametrize("build", [SampleClient, AsyncSampleClient], ids=["Client", "AsyncClient"])
def test_a_client_built_with_no_arguments_sends_through_its_own_httpx2_client(
    build: Build, http: HttpMock
):
    http.get(URL, json={"ok": True})
    client = build()

    response = fetch(client)

    state = client._state
    assert state.owns_http
    assert isinstance(state.http, httpx2.Client if build is SampleClient else httpx2.AsyncClient)
    assert state.http.follow_redirects
    assert state.http.timeout == httpx2.Timeout(None)
    assert response.json() == {"ok": True}
    [call] = http.calls
    for name, value in DEFAULT_HEADERS.items():
        assert call.request.headers[name] == value


def test_the_package_root_names_the_same_classes():
    assert greenrobin_stocks.Client is Client
    assert greenrobin_stocks.AsyncClient is AsyncClient


# A header set on one client reaches only its own requests


PAIRS = [
    (SampleClient, SampleClient),
    (AsyncSampleClient, AsyncSampleClient),
    (SampleClient, AsyncSampleClient),
    (AsyncSampleClient, SampleClient),
]


@pytest.mark.parametrize(
    ("build_a", "build_b"),
    PAIRS,
    ids=["two Clients", "two AsyncClients", "Client then AsyncClient", "AsyncClient then Client"],
)
def test_a_header_set_on_one_client_reaches_only_its_requests(
    build_a: Build, build_b: Build, http: HttpMock
):
    http.get(URL, json={})
    a, b = build_a(), build_b()

    a._state.set_header("Authorization", AUTHORIZATION)
    fetch(a)
    fetch(b)

    sent_a, sent_b = (call.request for call in http.calls)
    assert sent_a.headers["Authorization"] == AUTHORIZATION
    assert "Authorization" not in sent_b.headers
    assert "Authorization" not in b._state.headers()


# A caller-built httpx2 client's transport, hook and header apply


def test_a_caller_built_client_carries_its_transport_hook_and_header_with_the_package_headers():
    reached: list[httpx2.Request] = []
    hooked: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        reached.append(request)
        return httpx2.Response(200)

    caller = httpx2.Client(
        transport=answering(handler),
        event_hooks={"request": [hooked.append]},
        headers={"X-Caller": "c"},
    )

    SampleClient(http_client=caller).fetch()

    [request] = reached
    assert hooked == [request]
    assert request.headers["X-Caller"] == "c"
    assert request.headers["X-Robinhood-API-Version"] == DEFAULT_HEADERS["X-Robinhood-API-Version"]


def test_a_caller_built_async_client_carries_its_transport_hook_and_header_with_the_package_headers():
    reached: list[httpx2.Request] = []
    hooked: list[httpx2.Request] = []

    async def handler(request: httpx2.Request) -> httpx2.Response:
        reached.append(request)
        return httpx2.Response(200)

    async def hook(request: httpx2.Request) -> None:
        hooked.append(request)

    async def main() -> None:
        async with httpx2.AsyncClient(
            transport=httpx2.MockTransport(handler),
            event_hooks={"request": [hook]},
            headers={"X-Caller": "ac"},
        ) as caller:
            await AsyncSampleClient(http_client=caller).fetch()

    asyncio.run(main())

    [request] = reached
    assert hooked == [request]
    assert request.headers["X-Caller"] == "ac"
    assert request.headers["X-Robinhood-API-Version"] == DEFAULT_HEADERS["X-Robinhood-API-Version"]


# Two clients on one caller-built httpx2 client stay independent


def test_two_clients_on_one_caller_built_client_keep_their_own_login_and_headers():
    reached: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        reached.append(request)
        return httpx2.Response(200)

    def hook(_: httpx2.Request) -> None:
        pass

    auth = httpx2.BasicAuth("synthetic-user", "synthetic-password")
    caller = httpx2.Client(
        transport=answering(handler),
        headers={"X-Caller": "c"},
        auth=auth,
        event_hooks={"request": [hook]},
        timeout=7,
        follow_redirects=False,
    )
    headers_before = caller.headers.copy()
    a, b = SampleClient(http_client=caller), SampleClient(http_client=caller)

    set_logged_in(a._state, True)
    a._state.set_header("X-Package", "a")
    a.guarded(URL)
    b.fetch()

    assert not b._state.logged_in
    assert "X-Package" not in b._state.headers()
    assert reached[0].headers["X-Package"] == "a"
    assert "X-Package" not in reached[1].headers
    assert caller.headers == headers_before
    assert caller.auth is auth
    assert caller.event_hooks == {"request": [hook], "response": []}
    assert caller.timeout == httpx2.Timeout(7)
    assert not caller.follow_redirects


# The guard checks its own client


def test_a_guarded_method_runs_on_the_logged_in_client_and_raises_on_the_other(http: HttpMock):
    http.get(URL, status=204)
    a, b = SampleClient(), SampleClient()
    set_logged_in(a._state, True)

    assert a.guarded(URL) == 204
    with pytest.raises(LoginRequiredError, match=r"^guarded can only be called when logged in$"):
        b.guarded(URL)

    assert len(http.calls) == 1


def test_a_guarded_coroutine_runs_on_the_logged_in_client_and_raises_on_the_other(
    http: HttpMock,
):
    http.get(URL, status=204)
    a, b = AsyncSampleClient(), AsyncSampleClient()
    set_logged_in(a._state, True)

    assert asyncio.run(a.guarded(URL)) == 204
    with pytest.raises(LoginRequiredError, match=r"^guarded can only be called when logged in$"):
        asyncio.run(b.guarded(URL))

    assert len(http.calls) == 1


def test_a_guarded_coroutine_checks_the_login_when_awaited_not_when_called(http: HttpMock):
    http.get(URL, status=204)
    client = AsyncSampleClient()

    pending = client.guarded(URL)
    set_logged_in(client._state, True)

    assert asyncio.run(pending) == 204


def test_the_guard_exception_is_an_exception():
    assert issubclass(LoginRequiredError, Exception)


@pytest.mark.parametrize(
    ("cls", "is_coroutine"), [(SampleClient, False), (AsyncSampleClient, True)]
)
def test_a_guarded_method_keeps_its_signature_name_and_coroutine_kind(
    cls: type[AnyClient], is_coroutine: bool
):
    method = cls.guarded

    assert str(inspect.signature(method)) == "(self, url: str) -> int"
    assert method.__name__ == "guarded"
    assert inspect.iscoroutinefunction(method) is is_coroutine


# Async clients don't block the event loop


def test_two_async_clients_wait_on_their_transports_while_another_coroutine_runs():
    order: list[str] = []

    async def main() -> tuple[httpx2.Response, httpx2.Response]:
        started = 0
        both_pending = asyncio.Event()
        released = asyncio.Event()

        async def handler(request: httpx2.Request) -> httpx2.Response:
            nonlocal started
            order.append(f"pending {request.url.path}")
            started += 1
            if started == 2:
                both_pending.set()
            await released.wait()
            return echo(request)

        async def other() -> None:
            await both_pending.wait()
            order.append("other ran")
            released.set()

        async with (
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as one,
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as two,
        ):
            a, b = AsyncSampleClient(http_client=one), AsyncSampleClient(http_client=two)
            first, second, _ = await asyncio.wait_for(
                asyncio.gather(a.fetch(f"{API}/a/"), b.fetch(f"{API}/b/"), other()), 5
            )
        return first, second

    first, second = asyncio.run(main())

    assert sorted(order[:2]) == ["pending /a/", "pending /b/"]
    assert order[2] == "other ran"
    assert first.json() == {"path": "/a/"}
    assert second.json() == {"path": "/b/"}


# The thread answer, documented and held


@pytest.mark.parametrize(
    ("cls", "http_type", "threads"),
    [
        (Client, "httpx2.Client", "may be used from several threads at once"),
        (AsyncClient, "httpx2.AsyncClient", "used from one event loop"),
    ],
)
def test_the_docstrings_state_the_thread_answer_closing_and_httpx2_types_only(
    cls: type[Client | AsyncClient], http_type: str, threads: str
):
    class_doc = " ".join((cls.__doc__ or "").split())
    init_doc = cls.__init__.__doc__ or ""
    entry = " ".join(init_doc.split("http_client:")[1].split("timeout:")[0].split())

    for doc in (class_doc, " ".join(init_doc.split())):
        assert threads in doc
        assert "close()" in doc
        assert "left open" in doc
    assert "with" in class_doc
    assert "timeout:" in init_doc
    named = re.findall(r"``([^`]+)``", entry)
    assert http_type in named
    assert all(name.startswith("httpx2.") for name in named)
    assert "requests" not in entry


def test_one_client_shared_by_several_threads_gives_each_its_own_response():
    workers = 8
    barrier = threading.Barrier(workers)

    def handler(request: httpx2.Request) -> httpx2.Response:
        n = request.url.path.strip("/")
        return httpx2.Response(200, json={"n": n, "header": request.headers.get(f"X-Thread-{n}")})

    client = SampleClient(http_client=httpx2.Client(transport=answering(handler)))

    def work(n: int) -> object:
        barrier.wait(5)
        client._state.set_header(f"X-Thread-{n}", str(n))
        return client.fetch(f"{API}/{n}/").json()

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(work, range(workers)))

    assert results == [{"n": str(n), "header": str(n)} for n in range(workers)]
    headers = client._state.headers()
    assert all(headers[f"X-Thread-{n}"] == str(n) for n in range(workers))


# A client's unmocked request fails its test


@pytest.mark.parametrize("build", [SampleClient, AsyncSampleClient], ids=["Client", "AsyncClient"])
def test_a_clients_unmocked_request_is_listed_and_fails_naming_it(build: Build, http: HttpMock):
    with pytest.raises(httpx2.ConnectError):
        fetch(build(), f"{API}/unmocked/")

    assert http.unmatched() == [f"GET {API}/unmocked/"]
    with pytest.raises(
        pytest.fail.Exception, match=f"unmocked request\\(s\\): GET {API}/unmocked/"
    ):
        fail_on_unmatched(http)
    http.reset()


# The constructor hook


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_request_hook_records_timeout_as_given(cls: type[Client | AsyncClient]):
    def timeout_of(client: Client | AsyncClient) -> float:
        return client._state.get(RequestSettings).timeout

    assert timeout_of(cls()) is OMITTED
    assert timeout_of(cls(timeout=5)) == 5


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_constructor_passes_timeout_to_the_request_hook_unchanged(
    cls: type[Client | AsyncClient], monkeypatch: pytest.MonkeyPatch
):
    received: list[tuple[ClientState, object, object]] = []

    def record(state: ClientState, *, timeout: float, max_retries: int) -> None:
        received.append((state, timeout, max_retries))

    monkeypatch.setattr(_request, "construct", record)
    retries = object()

    clients = [cls(), cls(timeout=None), cls(timeout=5, max_retries=retries)]  # pyright: ignore[reportArgumentType] -- None and an object reach the hook, which refuses them

    assert [state for state, _, _ in received] == [client._state for client in clients]
    timeouts = [timeout for _, timeout, _ in received]
    assert timeouts[0] is OMITTED
    assert timeouts[1] is None
    assert timeouts[2] == 5
    max_retries = [given for _, _, given in received]
    assert max_retries[:2] == [_request.MAX_RETRIES, _request.MAX_RETRIES]
    assert max_retries[2] is retries


def test_a_raising_hook_fails_construction_and_closes_the_clients_own_httpx2_client(
    monkeypatch: pytest.MonkeyPatch,
):
    states: list[ClientState] = []

    def refuse(state: ClientState, *, timeout: float, max_retries: int) -> None:
        states.append(state)
        raise ValueError("timeout must be positive")

    monkeypatch.setattr(_request, "construct", refuse)

    with pytest.raises(ValueError, match="timeout must be positive"):
        Client(timeout=-1)
    with pytest.raises(ValueError, match="timeout must be positive"):
        AsyncClient(timeout=-1)

    sync_state, _ = states
    assert sync_state.http.is_closed


def test_a_raising_hook_leaves_a_caller_built_httpx2_client_open(
    monkeypatch: pytest.MonkeyPatch,
):
    def refuse(state: ClientState, *, timeout: float, max_retries: int) -> None:
        raise ValueError("refused")

    monkeypatch.setattr(_request, "construct", refuse)
    caller = httpx2.Client()

    with pytest.raises(ValueError, match="refused"):
        Client(http_client=caller)
    assert not caller.is_closed


def test_an_http_client_of_the_other_kind_is_refused_at_construction():
    with pytest.raises(TypeError, match=r"^http_client must be an httpx2\.Client, not "):
        Client(http_client=httpx2.AsyncClient())  # pyright: ignore[reportArgumentType] -- the wrong kind is the test
    with (
        httpx2.Client() as wrong_for_async,
        pytest.raises(TypeError, match=r"^http_client must be an httpx2\.AsyncClient, not "),
    ):
        AsyncClient(http_client=wrong_for_async)  # pyright: ignore[reportArgumentType] -- the wrong kind is the test


def fresh_clients_module() -> ModuleType:
    """Execute ``_clients.py`` again, outside ``sys.modules``, so its docstrings re-complete."""
    spec = importlib.util.find_spec("greenrobin_stocks._clients")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_docstrings_are_completed_from_the_request_fragments(monkeypatch: pytest.MonkeyPatch):
    # Only the request slot's fragments, so its section is the last one.
    for slot in SLOTS:
        monkeypatch.setattr(slot, "CLIENT_DOC", "")
    monkeypatch.setattr(_request, "TIMEOUT_DOC", " Defaults to 12 seconds.")
    monkeypatch.setattr(_request, "CLIENT_DOC", "Requests are bounded by the fragment.")

    module = fresh_clients_module()

    for cls in (module.Client, module.AsyncClient):
        assert (cls.__doc__ or "").rstrip().endswith("Requests are bounded by the fragment.")
        assert "in seconds. Defaults to 12 seconds." in (cls.__init__.__doc__ or "")
        assert "{" not in (cls.__doc__ or "") + (cls.__init__.__doc__ or "")


def test_with_empty_fragments_no_placeholder_is_left():
    for cls in (Client, AsyncClient):
        assert "{" not in (cls.__doc__ or "") + (cls.__init__.__doc__ or "")


# The omitted marker


def test_the_omitted_marker_reads_as_a_default_and_equals_only_itself():
    same = OMITTED
    assert repr(OMITTED) == "<default>"
    assert same == OMITTED
    for other in (0, 0.0, 5, -1.5, None, float("inf"), "<default>"):
        assert other != OMITTED
        assert other != OMITTED


def test_the_omitted_marker_stays_itself_through_copy_and_pickle():
    assert copy.copy(OMITTED) is OMITTED
    assert copy.deepcopy(OMITTED) is OMITTED
    assert pickle.loads(pickle.dumps(OMITTED)) is OMITTED  # noqa: S301 -- loads only what it dumped


# The constructors follow the convention, alike on both clients


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_constructor_follows_the_convention(cls: type[Client | AsyncClient]):
    assert_follows_convention(cls.__init__)


def test_both_constructors_take_the_same_parameters():
    def shape(cls: type[Client | AsyncClient]) -> list[tuple[str, object, object]]:
        parameters = list(inspect.signature(cls).parameters.values())
        return [(p.name, p.kind, p.default) for p in parameters]

    assert shape(Client) == shape(AsyncClient)
    assert [name for name, _, _ in shape(Client)] == [
        "http_client",
        "timeout",
        "max_retries",
        "session_path",
        "session_name",
        "store_session",
        "expires_in",
        "scope",
        "keep_alive_age",
    ]
    assert "timeout: float = <default>," in str(inspect.signature(Client))
    assert "max_retries: int = 3," in str(inspect.signature(Client))


# Closing


def test_close_closes_an_own_httpx2_client_and_leaves_a_caller_built_one_open():
    own = Client()
    caller = httpx2.Client()

    own.close()
    Client(http_client=caller).close()

    assert own._state.http.is_closed
    assert not caller.is_closed


def test_with_gives_the_client_and_closes_only_an_own_httpx2_client_also_on_an_exception():
    caller = httpx2.Client()
    with Client() as own, Client(http_client=caller) as borrowed:
        assert isinstance(own, Client)
        assert not own._state.http.is_closed
    with pytest.raises(RuntimeError, match="inside"), Client() as failing:
        raise RuntimeError("inside")

    assert own._state.http.is_closed
    assert failing._state.http.is_closed
    assert not borrowed._state.http.is_closed
    assert not caller.is_closed


def test_async_close_and_async_with_close_only_an_own_httpx2_client_also_on_an_exception():
    async def main() -> tuple[list[AsyncClient], httpx2.AsyncClient]:
        caller = httpx2.AsyncClient()
        closed = AsyncClient()
        await closed.close()
        await AsyncClient(http_client=caller).close()
        async with AsyncClient() as own, AsyncClient(http_client=caller) as borrowed:
            assert isinstance(own, AsyncClient)
            assert not own._state.http.is_closed
        failing = AsyncClient()
        with pytest.raises(RuntimeError, match="inside"):
            async with failing:
                raise RuntimeError("inside")
        assert not borrowed._state.http.is_closed
        return [closed, own, failing], caller

    own_clients, caller = asyncio.run(main())

    assert all(client._state.http.is_closed for client in own_clients)
    assert not caller.is_closed
