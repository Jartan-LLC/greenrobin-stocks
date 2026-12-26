"""The session hook: called before each send, once more on a 401, then one resend.

A test hook (``RecordingHook``) is installed for one client the way the session side will,
with ``install_session_hook``; it records each call and what the request had seen.
"""

import asyncio
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from greenrobin_stocks import AsyncClient, Client, RequestRefusedError, RetryLaterError
from greenrobin_stocks._core import ClientState, Routine, run_async, run_sync, wait
from greenrobin_stocks._request import NO_SESSION_HOOK, install_session_hook, paginate, request
from greenrobin_stocks._request.attempt import RESENDING
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun, run_routine
from tests.request.support import (
    API,
    EVERY_KIND_RESULT,
    JSON_PAYLOAD,
    KIND_COUNT,
    RENEWED_AUTHORIZATION,
    URL,
    GatedClock,
    HookCall,
    RecordingHook,
    every_kind,
    get,
    raising,
    register_every_kind,
    renew,
    run_built,
)

pytestmark = pytest.mark.unit

METHODS: tuple[Method, ...] = ("GET", "POST", "PATCH", "DELETE")
# No digit in the path, so the redacted URL a message names is this one.
REFRESH = f"{API}/synthetic-token/"
DATA = {"ok": True}
BUG_CLAUSE = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)


class SyntheticHookError(Exception):
    """Raised by a test hook."""


def hooked(client: Client, http: HttpMock, **calls: HookCall | None) -> RecordingHook:
    hook = RecordingHook(http, **calls)
    install_session_hook(client._state, hook)
    return hook


def send(client: Client, method: Method, url: str = URL) -> object:
    body = JSON_PAYLOAD if method in {"POST", "PATCH"} else None
    return run_routine(client, request(client._state, method, url, json=body))


# The logged-in client's hook, which does nothing


def test_with_the_logged_in_clients_hook_each_request_is_sent_once(client: Client, http: HttpMock):
    register_every_kind(http)

    assert run_routine(client, every_kind(client._state)) == EVERY_KIND_RESULT
    assert len(http.calls) == KIND_COUNT


@pytest.mark.parametrize("method", METHODS)
def test_with_the_logged_in_clients_hook_a_401_is_sent_twice_then_refused(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, URL, status=401, json={"answer": 1})
    http.add(method, URL, status=401, json={"answer": 2})
    http.add(method, URL, json=DATA)  # answers only a third send, which must not happen

    with pytest.raises(RequestRefusedError) as raised:
        send(client, method)

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (401, {"answer": 2})
    assert len(http.calls) == 2


# The pre-request call runs once before each send, for that client


def test_the_hook_runs_before_each_page(client: Client, http: HttpMock):
    first, second, third = (f"{API}/hooked-pages/{n}/" for n in (1, 2, 3))
    http.get(first, json={"results": [1], "next": second})
    http.get(second, json={"results": [2], "next": third})
    http.get(third, json={"results": [3], "next": None})
    hook = hooked(client, http)

    assert run_routine(client, paginate(client._state, first)) == [1, 2, 3]
    assert hook.records == [("before", 0), ("before", 1), ("before", 2)]
    assert all(state is client._state for state in hook.states)


def test_the_hook_runs_before_each_retry(client: Client, http: HttpMock):
    http.get(URL, status=503, headers={"Retry-After": "1"})
    http.get(URL, status=503, headers={"Retry-After": "1"})
    http.get(URL, json=DATA)
    hook = hooked(client, http)

    assert send(client, "GET") == DATA
    assert hook.records == [("before", 0), ("before", 1), ("before", 2)]


# One 401 call, then one resend with the authorization the hook left


@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_a_401_gets_one_hook_call_and_one_resend_with_the_new_authorization(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, URL, status=401, json={"detail": "expired"})
    http.add(method, URL, status=201, json={"id": "synthetic-order"})
    hook = hooked(client, http, unauthorized=renew)

    assert send(client, method) == {"id": "synthetic-order"}
    assert hook.records == [("before", 0), ("401", SYNTHETIC_AUTHORIZATION), ("before", 1)]
    first, resent = (call.request for call in http.calls)
    assert first.headers["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert resent.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert (resent.url, resent.content) == (first.url, first.content)


# A second 401 is refused, with no second 401 call


def test_a_second_401_is_refused_without_another_hook_call(client: Client, http: HttpMock):
    http.get(URL, status=401)
    http.get(URL, status=401)
    http.get(URL, json=DATA)  # answers only a third send, which must not happen
    hook = hooked(client, http, unauthorized=renew)

    with pytest.raises(RequestRefusedError) as raised:
        send(client, "GET")

    assert raised.value.status == 401
    assert len(http.calls) == 2
    assert [name for name, _ in hook.records].count("401") == 1


# A call that can't be sent never reaches the hook


def test_json_and_data_together_raise_before_the_hook_runs(client: Client, http: HttpMock):
    hook = hooked(client, http)

    with pytest.raises(ValueError, match="json= and data=") as raised:
        run_routine(client, request(client._state, "POST", URL, json={"a": "1"}, data={"a": "1"}))

    assert str(raised.value) == (
        f"pass the body as json= or as data=, not both: json= and data= were given; {BUG_CLAUSE}"
    )
    assert hook.records == []
    assert http.calls == []


def test_a_header_naming_authorization_raises_before_the_hook_runs(client: Client, http: HttpMock):
    hook = hooked(client, http)

    with pytest.raises(ValueError, match="may not set Authorization") as raised:
        run_routine(
            client, request(client._state, "GET", URL, headers={"Authorization": "planted"})
        )

    assert str(raised.value) == f"a request's headers= may not set Authorization; {BUG_CLAUSE}"
    assert hook.records == []
    assert http.calls == []


def test_authorized_false_on_a_hooked_request_raises_before_the_hook_runs(
    client: Client, http: HttpMock
):
    hook = hooked(client, http)

    with pytest.raises(ValueError, match="authorized=False needs hooked=False") as raised:
        run_routine(client, request(client._state, "GET", URL, authorized=False))

    assert str(raised.value) == (
        f"a request sent with authorized=False needs hooked=False; {BUG_CLAUSE}"
    )
    assert hook.records == []
    assert http.calls == []


# A hook's exception propagates unchanged, and nothing more is sent


def test_a_raising_pre_request_call_sends_nothing(client: Client, http: HttpMock):
    error = SyntheticHookError("synthetic")
    hooked(client, http, before=raising(error))

    with pytest.raises(SyntheticHookError) as raised:
        send(client, "POST")

    assert raised.value is error
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert http.calls == []


def test_a_raising_401_call_stops_the_resend(client: Client, http: HttpMock):
    http.post(URL, status=401)
    error = SyntheticHookError("synthetic")
    hooked(client, http, unauthorized=raising(error))

    with pytest.raises(SyntheticHookError) as raised:
        send(client, "POST")

    assert raised.value is error
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert len(http.calls) == 1


# A retry and the 401 resend compose on one GET


def test_a_retry_and_the_401_resend_compose(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, status=503, headers={"Retry-After": "1"})
    http.get(URL, status=401)
    http.get(URL, json=DATA)
    hook = hooked(client, http)

    assert send(client, "GET") == DATA
    assert len(http.calls) == 3
    assert [name for name, _ in hook.records].count("401") == 1
    assert harness_run.clock.waits == [1.0]


# The hook's own requests skip the hook and are not resent on a 401


def test_a_request_from_the_pre_request_call_skips_the_hook(client: Client, http: HttpMock):
    http.post(REFRESH, json={"access_token": "synthetic"})
    http.get(URL, json=DATA)
    sent: list[str] = []

    def refresh(state: ClientState) -> Routine[None]:
        if not sent:  # once, so a wrongly hooked refresh can't recurse
            sent.append("refresh")
            yield from request(state, "POST", REFRESH, hooked=False)

    hook = hooked(client, http, before=refresh)

    assert send(client, "GET") == DATA
    assert hook.records == [("before", 0)]
    assert [str(call.request.url) for call in http.calls] == [REFRESH, URL]


@pytest.mark.parametrize("from_call", ["before", "unauthorized"])
def test_a_401_to_the_hooks_own_request_is_refused_after_one_send(
    client: Client, http: HttpMock, from_call: str
):
    http.post(REFRESH, status=401)
    http.get(URL, status=401)
    http.get(URL, status=401)
    http.get(URL, json=DATA)  # answers only a third send, which must not happen
    calls: list[str] = []

    def refresh(state: ClientState) -> Routine[None]:
        if not calls:
            calls.append("refresh")
            yield from request(state, "POST", REFRESH, hooked=False)

    hook = hooked(client, http, **{from_call: refresh})

    with pytest.raises(RequestRefusedError) as raised:
        send(client, "GET")

    assert (raised.value.status, raised.value.url) == (401, REFRESH)
    sent_to = [str(call.request.url) for call in http.calls]
    assert sent_to.count(REFRESH) == 1
    assert len(hook.records) == (1 if from_call == "before" else 2)


# A request sent while the hook waits for another still calls the hook


def test_a_request_sent_while_the_hook_waits_still_calls_the_hook(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    url_a, url_b = f"{URL}a/", f"{URL}b/"
    http.get(url_a, json={"request": "A"})
    http.get(url_b, status=401)
    http.get(url_b, json={"request": "B"})
    clock = GatedClock()
    underlying = harness_run.client
    underlying._state.set_clock(clock)
    waited: list[bool] = []

    def wait_once(state: ClientState) -> Routine[None]:
        if not waited:  # only request A's first call waits
            waited.append(True)
            yield from wait(1)

    hook = RecordingHook(http, before=wait_once)
    install_session_hook(underlying._state, hook)

    if isinstance(underlying, Client):
        with ThreadPoolExecutor(1) as pool:
            a = pool.submit(run_sync, underlying._state, request(underlying._state, "GET", url_a))
            assert clock.entered.wait(5)
            b = run_sync(underlying._state, request(underlying._state, "GET", url_b))
            during = (list(hook.records), [str(c.request.url) for c in http.calls])
            clock.release()
            results = (a.result(5), b)
    else:
        results, during = asyncio.run(
            _async_a_then_b(underlying, clock, hook, http, url_a=url_a, url_b=url_b)
        )

    assert results == ({"request": "A"}, {"request": "B"})
    # A's own pre-request call, then, while it waited: B's pre-request call, its 401 call, its
    # resend's pre-request call.
    assert during == (
        [("before", 0), ("before", 0), ("401", SYNTHETIC_AUTHORIZATION), ("before", 1)],
        [url_b, url_b],
    )


async def _async_a_then_b(  # noqa: PLR0913 -- the scenario's parts
    client: AsyncClient,
    clock: GatedClock,
    hook: RecordingHook,
    http: HttpMock,
    *,
    url_a: str,
    url_b: str,
) -> tuple[tuple[object, object], tuple[list[tuple[str, object]], list[str]]]:
    task_a = asyncio.create_task(run_async(client._state, request(client._state, "GET", url_a)))
    await asyncio.wait_for(clock.aentered.wait(), 5)
    b = await run_async(client._state, request(client._state, "GET", url_b))
    during = (list(hook.records), [str(c.request.url) for c in http.calls])
    clock.release()
    a = await asyncio.wait_for(task_a, 5)
    return (a, b), during


# Only the client whose hook it is calls it


def test_only_the_hooked_clients_requests_call_its_hook(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, json=DATA)
    hook = hooked(client, http)

    run_built(harness_run.kind, get(), own=True)
    assert hook.records == []
    send(client, "GET")

    assert hook.records == [("before", 1)]
    assert hook.states == [client._state]


# An AsyncClient awaits a waiting hook, and other tasks run meanwhile


def test_an_async_clients_waiting_hook_lets_other_tasks_run(http: HttpMock):
    http.get(URL, json=DATA)
    clock = GatedClock()

    def wait_in_hook(state: ClientState) -> Routine[None]:
        yield from wait(1)

    async def scenario() -> tuple[object, list[str]]:
        async with AsyncClient() as client:
            client._state.set_clock(clock)
            install_session_hook(client._state, RecordingHook(http, before=wait_in_hook))
            order: list[str] = []

            async def other() -> None:
                await clock.aentered.wait()
                order.append("ran while the hook waited")
                clock.release()

            result, _ = await asyncio.wait_for(
                asyncio.gather(
                    run_async(client._state, request(client._state, "GET", URL)), other()
                ),
                5,
            )
            return result, order

    result, order = asyncio.run(scenario())

    assert result == DATA
    assert order == ["ran while the hook waited"]
    assert clock.waits == [1]


# A refresh answered 429 raises at once; unhooked GETs are retried


def test_a_refresh_answered_429_raises_retry_later_and_the_request_is_never_sent(
    client: Client, http: HttpMock
):
    http.post(REFRESH, status=429, headers={"Retry-After": "5"})

    def refresh(state: ClientState) -> Routine[None]:
        yield from request(state, "POST", REFRESH, hooked=False)

    hooked(client, http, before=refresh)

    with pytest.raises(RetryLaterError) as raised:
        send(client, "GET")

    assert (raised.value.url, raised.value.retry_after) == (REFRESH, 5.0)
    assert [str(call.request.url) for call in http.calls] == [REFRESH]


def test_an_unhooked_get_answered_429_is_retried(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, status=429, headers={"Retry-After": "1"})
    http.get(URL, json=DATA)
    hook = hooked(client, http)

    assert run_routine(client, request(client._state, "GET", URL, hooked=False)) == DATA
    assert len(http.calls) == 2
    assert harness_run.clock.waits == [1.0]
    assert hook.records == []


# Installing: the default restores, and a hook installed mid-request applies from the next


def test_installing_no_session_hook_restores_the_default(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    caplog.set_level(logging.INFO)
    http.get(URL, status=401)
    http.get(URL, json=DATA)  # answers only a second send, which must not happen
    hook = hooked(client, http)
    install_session_hook(client._state, NO_SESSION_HOOK)

    with pytest.raises(RequestRefusedError) as raised:
        send(client, "GET")

    assert raised.value.status == 401
    assert hook.records == []
    assert len(http.calls) == 1
    assert RESENDING not in [record.msg for record in caplog.records]


def test_a_hook_installed_while_a_request_runs_applies_from_the_next_request(
    client: Client, http: HttpMock
):
    http.get(URL, status=401)
    http.get(URL, json=DATA)
    later = RecordingHook(http)

    def swap(state: ClientState) -> Routine[None]:
        install_session_hook(state, later)
        yield from ()

    first = hooked(client, http, before=swap)

    assert send(client, "GET") == DATA
    assert [name for name, _ in first.records] == ["before", "401", "before"]
    assert later.records == []
    send(client, "GET")
    assert later.records == [("before", 2)]


def test_threads_sharing_a_client_each_call_the_hook(http: HttpMock):
    http.get(URL, json=DATA)
    barrier = threading.Barrier(2)

    def meet(state: ClientState) -> Routine[None]:
        barrier.wait(5)  # both requests are in their pre-request call together
        yield from ()

    with Client() as client:
        hook = RecordingHook(http, before=meet)
        install_session_hook(client._state, hook)
        with ThreadPoolExecutor(2) as pool:
            futures = [
                pool.submit(run_sync, client._state, request(client._state, "GET", URL))
                for _ in range(2)
            ]
            assert [future.result(5) for future in futures] == [DATA, DATA]

    assert [name for name, _ in hook.records] == ["before", "before"]
