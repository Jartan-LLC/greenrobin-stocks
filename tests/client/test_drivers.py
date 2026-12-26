"""The two drivers: each rule for answering a routine's effects, on both of them.

Every test runs a routine on the sync driver and on the async one, over an httpx2 client
built on a ``MockTransport``.
"""

import asyncio
import contextvars
import gc
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from types import FrameType
from typing import Any, Literal, TypeVar, cast

import httpx2
import pytest

from greenrobin_stocks._core import (
    ClientState,
    Routine,
    blocking,
    drivers,
    lock,
    new_async_state,
    new_sync_state,
    run_async,
    run_sync,
    send,
    wait,
)

pytestmark = pytest.mark.unit

BUG_CLAUSE = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)

Kind = Literal["sync", "async"]
KINDS: tuple[Kind, ...] = ("sync", "async")

URL = "https://api.example.test/things/"
MARK: contextvars.ContextVar[str] = contextvars.ContextVar("MARK", default="unset")

Handler = Callable[[httpx2.Request], Any]
T = TypeVar("T")


def state_for(
    kind: Kind,
    handler: Handler,
    *,
    follow_redirects: bool = False,
    auth: tuple[str, str] | None = None,
) -> ClientState:
    transport = httpx2.MockTransport(handler)
    if kind == "sync":
        return new_sync_state(
            httpx2.Client(transport=transport, follow_redirects=follow_redirects, auth=auth)
        )
    return new_async_state(
        httpx2.AsyncClient(transport=transport, follow_redirects=follow_redirects, auth=auth)
    )


def run(kind: Kind, state: ClientState, routine: Routine[T]) -> T:
    if kind == "sync":
        return run_sync(state, routine)
    return asyncio.run(run_async(state, routine))


def ok(_: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200)


class RecordingClock:
    """A fake clock: records each wait instead of sleeping."""

    def __init__(self) -> None:
        self.waits: list[tuple[str, float]] = []

    def now(self) -> float:
        return 0.0

    def sleep(self, seconds: float) -> None:
        self.waits.append(("sleep", seconds))

    async def asleep(self, seconds: float) -> None:
        self.waits.append(("asleep", seconds))


# Send


@pytest.mark.parametrize("kind", KINDS)
def test_send_passes_the_yielded_request_to_the_states_client_and_returns_its_response(
    kind: Kind,
):
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(201, json={"n": 1})

    state = state_for(kind, handler)
    request = state.http.build_request("POST", URL, json={"a": 1})

    def routine() -> Routine[httpx2.Response]:
        return (yield from send(request))

    response = run(kind, state, routine())

    assert seen == [request]
    assert seen[0] is request
    assert response.request is request
    assert (response.status_code, response.json()) == (201, {"n": 1})


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("follow", [True, False])
def test_send_keeps_the_httpx2_clients_own_redirect_setting(kind: Kind, follow: bool):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/from/":
            return httpx2.Response(302, headers={"Location": "/to/"})
        return httpx2.Response(200)

    state = state_for(kind, handler, follow_redirects=follow)

    def routine() -> Routine[httpx2.Response]:
        return (yield from send(state.http.build_request("GET", "https://h.test/from/")))

    response = run(kind, state, routine())

    assert (response.status_code, response.url.path) == (
        (200, "/to/") if follow else (302, "/from/")
    )


def redirecting_from_to(sent: list[str]) -> Handler:
    """A handler redirecting ``/from/`` to ``/to/``, recording each path the transport got."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.url.path)
        if request.url.path == "/from/":
            return httpx2.Response(302, headers={"Location": "/to/"})
        return httpx2.Response(200)

    return handler


@pytest.mark.parametrize("kind", KINDS)
def test_a_send_that_refuses_redirects_returns_the_302_on_a_client_that_follows_them(kind: Kind):
    sent: list[str] = []
    state = state_for(kind, redirecting_from_to(sent), follow_redirects=True)

    def routine() -> Routine[httpx2.Response]:
        request = state.http.build_request("GET", "https://h.test/from/")
        return (yield from send(request, follow_redirects=False))

    response = run(kind, state, routine())

    assert (response.status_code, response.url.path) == (302, "/from/")
    assert response.next_request is not None
    assert response.next_request.url == "https://h.test/to/"
    assert sent == ["/from/"]


@pytest.mark.parametrize("kind", KINDS)
def test_a_send_that_follows_redirects_follows_them_on_a_client_that_does_not(kind: Kind):
    sent: list[str] = []
    state = state_for(kind, redirecting_from_to(sent), follow_redirects=False)

    def routine() -> Routine[httpx2.Response]:
        request = state.http.build_request("GET", "https://h.test/from/")
        return (yield from send(request, follow_redirects=True))

    response = run(kind, state, routine())

    assert (response.status_code, response.url.path) == (200, "/to/")
    assert sent == ["/from/", "/to/"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("client_auth", [True, False])
def test_a_send_carries_the_httpx2_clients_auth_unless_it_turns_it_off(
    kind: Kind, client_auth: bool
):
    sent: list[str | None] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.headers.get("Authorization"))
        return httpx2.Response(200)

    state = state_for(kind, handler, auth=("user", "pass"))

    def routine() -> Routine[httpx2.Response]:
        return (yield from send(state.http.build_request("GET", URL), client_auth=client_auth))

    run(kind, state, routine())

    assert sent == (["Basic dXNlcjpwYXNz"] if client_auth else [None])


def test_the_sync_driver_sends_in_the_calling_thread_with_the_routines_context():
    seen: list[tuple[int, str]] = []

    def handler(_: httpx2.Request) -> httpx2.Response:
        seen.append((threading.get_ident(), MARK.get()))
        return httpx2.Response(200)

    state = state_for("sync", handler)

    def routine() -> Routine[None]:
        token = MARK.set("sending")
        try:
            yield from send(state.http.build_request("GET", URL))
        finally:
            MARK.reset(token)

    run_sync(state, routine())

    assert seen == [(threading.get_ident(), "sending")]


def test_the_async_driver_awaits_the_send_in_the_calling_task_with_the_routines_context():
    seen: list[tuple[asyncio.Task[Any] | None, str]] = []

    def handler(_: httpx2.Request) -> httpx2.Response:
        seen.append((asyncio.current_task(), MARK.get()))
        return httpx2.Response(200)

    state = state_for("async", handler)

    def routine() -> Routine[None]:
        token = MARK.set("sending")
        try:
            yield from send(state.http.build_request("GET", URL))
        finally:
            MARK.reset(token)

    async def main() -> asyncio.Task[Any] | None:
        await run_async(state, routine())
        return asyncio.current_task()

    caller = asyncio.run(main())

    assert seen == [(caller, "sending")]


# Wait


@pytest.mark.parametrize(("kind", "expected"), [("sync", "sleep"), ("async", "asleep")])
def test_a_wait_goes_to_the_states_clock(kind: Kind, expected: str):
    state = state_for(kind, ok)
    clock = RecordingClock()
    state.set_clock(clock)

    def routine() -> Routine[str]:
        yield from wait(1.5)
        yield from wait(0)
        return "waited"

    assert run(kind, state, routine()) == "waited"
    assert clock.waits == [(expected, 1.5), (expected, 0)]


# Blocking


def test_the_sync_driver_runs_a_blocking_call_inline():
    state = state_for("sync", ok)

    def routine() -> Routine[tuple[int, str]]:
        token = MARK.set("blocking")
        try:
            return (yield from blocking(lambda: (threading.get_ident(), MARK.get())))
        finally:
            MARK.reset(token)

    assert run_sync(state, routine()) == (threading.get_ident(), "blocking")


def test_the_async_driver_runs_a_blocking_call_on_another_thread_with_the_context_copied():
    state = state_for("async", ok)

    def routine() -> Routine[tuple[int, str]]:
        token = MARK.set("blocking")
        try:
            return (yield from blocking(lambda: (threading.get_ident(), MARK.get())))
        finally:
            MARK.reset(token)

    ident, mark = asyncio.run(run_async(state, routine()))

    assert ident != threading.get_ident()
    assert mark == "blocking"


# Lock


def hold(name: str) -> Routine[object]:
    handle = yield from lock(name)
    handle.release()
    return handle


def named_lock(handle: object) -> object:
    """The lock behind a driver's handle."""
    return cast("drivers._ThreadLockHandle | drivers._LoopLockHandle", handle).lock


def test_the_sync_driver_hands_out_one_thread_lock_per_name_across_states():
    first = named_lock(run_sync(state_for("sync", ok), hold("drivers-sync-shared")))
    second = named_lock(run_sync(state_for("sync", ok), hold("drivers-sync-shared")))
    other = named_lock(run_sync(state_for("sync", ok), hold("drivers-sync-other")))

    assert isinstance(first, type(threading.Lock()))
    assert first is second
    assert other is not first


def test_the_async_driver_hands_out_one_asyncio_lock_per_name_on_a_loop_and_new_ones_per_loop():
    async def on_one_loop() -> tuple[object, object, object]:
        return (
            await run_async(state_for("async", ok), hold("drivers-async-shared")),
            await run_async(state_for("async", ok), hold("drivers-async-shared")),
            await run_async(state_for("async", ok), hold("drivers-async-other")),
        )

    first, second, other = map(named_lock, asyncio.run(on_one_loop()))
    on_a_later_loop = named_lock(
        asyncio.run(run_async(state_for("async", ok), hold("drivers-async-shared")))
    )

    assert isinstance(first, asyncio.Lock)
    assert first is second
    assert other is not first
    assert on_a_later_loop is not first


def test_a_names_thread_lock_leaves_the_registry_once_no_routine_holds_it():
    name = "drivers-sync-released"
    held = named_lock(run_sync(state_for("sync", ok), hold(name)))
    assert drivers._thread_locks.get(name) is held

    del held
    gc.collect()

    # A lock name per client would otherwise stay in the registry for the process's life.
    assert name not in drivers._thread_locks


def test_a_names_asyncio_lock_leaves_its_loops_registry_once_no_routine_holds_it():
    name = "drivers-async-released"

    async def on_one_loop() -> tuple[bool, bool]:
        held = named_lock(await run_async(state_for("async", ok), hold(name)))
        locks = drivers._loop_locks[asyncio.get_running_loop()]
        registered = locks.get(name) is held
        del held
        gc.collect()
        return registered, name in locks

    registered, still_there = asyncio.run(on_one_loop())

    assert registered
    assert not still_there


class ContendedLock:
    """A named thread lock recording that an acquire found it held, before waiting for it."""

    def __init__(self) -> None:
        self.real = threading.Lock()
        self.contended = threading.Event()

    def acquire(self) -> bool:
        if self.real.acquire(blocking=False):
            return True
        self.contended.set()
        return self.real.acquire()

    def release(self) -> None:
        self.real.release()


def test_two_sync_states_asking_one_name_exclude_each_other():
    name = "drivers-sync-exclusion"
    order: list[str] = []
    first_holds = threading.Event()
    release_first = threading.Event()
    # Held here, so the registry hands this lock to both states for as long as the test runs.
    shared = ContendedLock()
    drivers._thread_locks[name] = cast("threading.Lock", shared)

    def first() -> Routine[None]:
        handle = yield from lock(name)
        try:
            order.append("first acquired")
            first_holds.set()
            yield from blocking(lambda: release_first.wait(5))
            order.append("first releases")
        finally:
            handle.release()

    def second() -> Routine[None]:
        handle = yield from lock(name)
        order.append("second acquired")
        handle.release()

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(run_sync, state_for("sync", ok), first())
        assert first_holds.wait(5)
        two = pool.submit(run_sync, state_for("sync", ok), second())

        # The second finds the first's hold and waits on it; a lock per state never would.
        assert shared.contended.wait(5)
        assert order == ["first acquired"]
        release_first.set()
        # Each result re-raises the thread's exception, or fails if the thread hasn't ended.
        one.result(5)
        two.result(5)

    assert order == ["first acquired", "first releases", "second acquired"]


class GatedClock(RecordingClock):
    """A fake clock whose awaited waits hold until ``release`` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def asleep(self, seconds: float) -> None:
        self.waiting.set()
        await self.release.wait()


def test_two_async_states_asking_one_name_on_one_loop_exclude_each_other():
    name = "drivers-async-exclusion"
    order: list[str] = []

    def first() -> Routine[None]:
        handle = yield from lock(name)
        try:
            order.append("first acquired")
            yield from wait(1)
            order.append("first releases")
        finally:
            handle.release()

    def second() -> Routine[None]:
        handle = yield from lock(name)
        order.append("second acquired")
        handle.release()

    async def main() -> None:
        gated = state_for("async", ok)
        clock = GatedClock()
        gated.set_clock(clock)
        one = asyncio.create_task(run_async(gated, first()))
        await clock.waiting.wait()
        two = asyncio.create_task(run_async(state_for("async", ok), second()))
        for _ in range(10):
            await asyncio.sleep(0)

        # Without the shared lock the second would have acquired by now.
        assert order == ["first acquired"]
        clock.release.set()
        await asyncio.gather(one, two)

    asyncio.run(main())

    assert order == ["first acquired", "first releases", "second acquired"]


def test_a_sync_handle_released_twice_leaves_a_later_hold_of_its_name_held():
    name = "drivers-sync-release-once"
    # Held here: the registry holds locks weakly, so a lookup after the run makes a new one.
    named = drivers._thread_lock(name)

    def routine() -> Routine[bool]:
        first = yield from lock(name)
        first.release()
        second = yield from lock(name)
        try:
            first.release()
            return drivers._thread_locks[name].locked()
        finally:
            second.release()

    still_held = run_sync(state_for("sync", ok), routine())

    assert still_held
    assert not named.locked()


def test_a_sync_handle_the_driver_released_at_an_early_end_releases_nothing_later():
    name = "drivers-sync-stale-handle"
    handles: list[object] = []
    named = drivers._thread_lock(name)

    def failing() -> Routine[None]:
        handle = yield from lock(name)
        handles.append(handle)
        raise ValueError("failed before its try")

    def keeping() -> Routine[object]:
        return (yield from lock(name))

    with pytest.raises(ValueError, match="failed before its try"):
        run_sync(state_for("sync", ok), failing())
    kept = run_sync(state_for("sync", ok), keeping())
    [stale] = handles
    cast("drivers._ThreadLockHandle", stale).release()

    # The driver freed the failing run's hold; the stale handle must not free the next one.
    assert named.locked()
    cast("drivers._ThreadLockHandle", kept).release()
    assert not named.locked()


# Failures


@pytest.mark.parametrize("kind", KINDS)
def test_an_effects_exception_is_thrown_into_the_routine_with_no_chaining_added(kind: Kind):
    raised = httpx2.ConnectError("refused")

    def handler(_: httpx2.Request) -> httpx2.Response:
        raise raised

    state = state_for(kind, handler)
    caught: list[httpx2.ConnectError] = []

    def routine() -> Routine[None]:
        try:
            yield from send(state.http.build_request("GET", URL))
        except httpx2.ConnectError as exc:
            caught.append(exc)
        # Raised after the handler: the driver's own handling would show as its context.
        raise KeyError("after")

    with pytest.raises(KeyError) as info:
        run(kind, state, routine())

    assert caught == [raised]
    assert caught[0] is raised
    assert raised.__context__ is None
    assert raised.__cause__ is None
    assert info.value.__context__ is None
    assert info.value.__cause__ is None


@pytest.mark.parametrize("kind", KINDS)
def test_a_blocking_calls_exception_reaches_the_routine_as_raised(kind: Kind):
    raised = ValueError("bad file")

    def fail() -> None:
        raise raised

    def routine() -> Routine[ValueError | None]:
        try:
            yield from blocking(fail)
        except ValueError as exc:
            return exc
        return None

    assert run(kind, state_for(kind, ok), routine()) is raised
    assert raised.__context__ is None


@pytest.mark.parametrize("kind", KINDS)
def test_the_routines_own_exception_reaches_the_caller_unchanged(kind: Kind):
    own = LookupError("not found")

    def routine() -> Routine[None]:
        yield from wait(0)
        raise own

    state = state_for(kind, ok)
    state.set_clock(RecordingClock())

    with pytest.raises(LookupError) as info:
        run(kind, state, routine())

    assert info.value is own
    assert info.value.__context__ is None


class Interruptible:
    """A routine holding a named lock around one effect, recording its handle and its finally."""

    def __init__(self, name: str, effect: Callable[[], Routine[object]]) -> None:
        self.handles: list[object] = []
        self.finished: list[str] = []
        self.routine = self._run(name, effect)

    def _run(self, name: str, effect: Callable[[], Routine[object]]) -> Routine[None]:
        handle = yield from lock(name)
        self.handles.append(handle)
        try:
            yield from effect()
        finally:
            handle.release()
            self.finished.append("finally ran")

    def assert_closed_and_released(self, lock_type: type) -> None:
        [handle] = self.handles
        held = named_lock(handle)
        assert isinstance(held, lock_type)
        assert self.finished == ["finally ran"]
        assert not cast("threading.Lock | asyncio.Lock", held).locked()


def interrupt() -> None:
    raise KeyboardInterrupt


def test_a_keyboard_interrupt_from_a_sync_blocking_call_closes_the_routine_and_propagates():
    held = Interruptible("drivers-interrupt-sync", lambda: blocking(interrupt))

    with pytest.raises(KeyboardInterrupt):
        run_sync(state_for("sync", ok), held.routine)

    held.assert_closed_and_released(type(threading.Lock()))


def test_an_interrupt_before_the_routine_receives_its_sync_lock_releases_the_lock():
    # A KeyboardInterrupt (Ctrl-C in a REPL) can land between two lines of the driver. The
    # trace raises one in ``run_sync`` at its first line after the lock is acquired, before
    # the routine has received it, so no ``finally`` of the routine can release it.
    acquired: list[threading.Lock] = []

    def in_run_sync(frame: FrameType, event: str, _: object) -> Any:
        answer = frame.f_locals.get("answer")
        if event == "line" and isinstance(answer, drivers._ThreadLockHandle):
            acquired.append(answer.lock)
            raise KeyboardInterrupt
        return in_run_sync

    def trace(frame: FrameType, _event: str, _arg: object) -> Any:
        return in_run_sync if frame.f_code is drivers.run_sync.__code__ else None

    def routine() -> Routine[None]:
        handle = yield from lock("drivers-interrupt-handover")
        handle.release()

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        with pytest.raises(KeyboardInterrupt):
            run_sync(state_for("sync", ok), routine())
    finally:
        sys.settrace(previous)

    [held] = acquired
    assert not held.locked()


def test_a_keyboard_interrupt_from_an_async_blocking_call_closes_the_routine_and_propagates():
    held = Interruptible("drivers-interrupt-async", lambda: blocking(interrupt))

    async def main() -> None:
        with pytest.raises(KeyboardInterrupt):
            await run_async(state_for("async", ok), held.routine)

    asyncio.run(main())

    held.assert_closed_and_released(asyncio.Lock)


def test_a_keyboard_interrupt_during_a_sync_send_closes_the_routine_and_propagates():
    def handler(_: httpx2.Request) -> httpx2.Response:
        raise KeyboardInterrupt

    state = state_for("sync", handler)
    held = Interruptible(
        "drivers-interrupt-send", lambda: send(state.http.build_request("GET", URL))
    )

    with pytest.raises(KeyboardInterrupt):
        run_sync(state, held.routine)

    held.assert_closed_and_released(type(threading.Lock()))


def test_a_cancellation_during_a_pending_async_send_closes_the_routine_and_propagates():
    sending = asyncio.Event()

    async def handler(_: httpx2.Request) -> httpx2.Response:
        sending.set()
        await asyncio.Event().wait()
        return httpx2.Response(200)

    state = state_for("async", handler)
    held = Interruptible("drivers-cancel-send", lambda: send(state.http.build_request("GET", URL)))

    async def main() -> None:
        task = asyncio.create_task(run_async(state, held.routine))
        await sending.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())

    held.assert_closed_and_released(asyncio.Lock)


def test_a_cancelled_async_blocking_call_keeps_its_lock_until_the_call_ends():
    name = "drivers-cancel-blocking"
    order: list[str] = []
    started = threading.Event()
    finish = threading.Event()

    def slow() -> None:
        started.set()
        finish.wait(5)
        order.append("first call ends")

    def first() -> Routine[None]:
        handle = yield from lock(name)
        try:
            yield from blocking(slow)
        finally:
            handle.release()

    def second() -> Routine[None]:
        handle = yield from lock(name)
        order.append("second acquired")
        handle.release()

    async def main() -> None:
        one = asyncio.create_task(run_async(state_for("async", ok), first()))
        await asyncio.to_thread(started.wait, 5)
        one.cancel()
        two = asyncio.create_task(run_async(state_for("async", ok), second()))
        for _ in range(10):
            await asyncio.sleep(0)

        # Releasing the lock at the cancellation would let the second in by now.
        assert order == []
        assert not one.done()
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await one
        await two

    asyncio.run(main())

    assert order == ["first call ends", "second acquired"]


def run_sync_on(state: ClientState, routine: Routine[None]) -> None:
    run_sync(state, routine)


def run_async_on(state: ClientState, routine: Routine[None]) -> None:
    asyncio.run(run_async(state, routine))


@pytest.mark.parametrize(
    ("kind", "runner", "message"),
    [
        ("async", run_sync_on, "the sync driver needs a state on an httpx2.Client"),
        ("sync", run_async_on, "the async driver needs a state on an httpx2.AsyncClient"),
    ],
    ids=["run_sync on an async state", "run_async on a sync state"],
)
def test_a_driver_refuses_a_state_of_the_other_kind(
    kind: Kind, runner: Callable[[ClientState, Routine[None]], None], message: str
):
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200)

    state = state_for(kind, handler)

    def routine() -> Routine[None]:
        yield from send(state.http.build_request("GET", URL))

    with pytest.raises(TypeError, match="httpx2") as raised:
        runner(state, routine())
    assert str(raised.value) == f"{message}; {BUG_CLAUSE}"
    assert sent == []
