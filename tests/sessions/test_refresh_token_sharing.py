"""``refresh_token()`` by sharers of one session file: one rotation, and the loop kept free.

Every sharer is a guarded client storing its session in one file under ``tmp_path``, logged in
from that file, answered by one ``TokenEndpoint`` that rotates the pair and refuses a used
refresh token, counting refreshes across all of them. The clients of a case share one fake
clock (set through ``_core``'s clock setter), so every issue time and every call's start sit
on one time line. Overlap is shown, not hoped for: a refresh is held at the endpoint until
the other sharer has entered its renewal; every wait and join is bounded.
"""

import asyncio
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import cast

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store
from tests.harness import FakeClock, Handler, build_client
from tests.sessions import support
from tests.sessions.cross_process import (
    SAMPLE_ANSWER,
    WAIT_SECONDS,
    TokenEndpoint,
    bearer,
    rotated_pair,
)
from tests.sessions.refresh_support import RefreshGate, arrive_on_refresh, observe_renew
from tests.sessions.renewal_support import (
    AsyncGuardedClient,
    AsyncHandler,
    GuardedClient,
    async_guarded_client,
    bound_clients,
)

pytestmark = pytest.mark.unit

LIFETIME = 3600
# How far the clock moves between one sharer's save and the other's call, in seconds.
LATER = 5
POLLS_WHILE_HELD = 3

FIRST = bearer(rotated_pair(1)[0])
SECOND = bearer(rotated_pair(2)[0])

MakeClient = Callable[[Handler], Client | AsyncClient]


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def clock() -> FakeClock:
    """The one clock every client of a case runs on."""
    return FakeClock()


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture(autouse=True)
def _session(session_file: Path, clock: FakeClock) -> None:
    """The shared file: the endpoint's initial pair, issued now for ``LIFETIME``."""
    support.write_session_file(
        session_file, support.saved_record(issued_at=clock.now(), expires_in=LIFETIME)
    )


@pytest.fixture(params=["Client", "AsyncClient"])
def make_client(
    request: pytest.FixtureRequest, session_dir: Path, clock: FakeClock
) -> Iterator[MakeClient]:
    """Build logged-in guarded clients of the run's kind on the shared file and clock.

    An ``AsyncClient`` built here is driven one call at a time, each on a new event loop.
    """
    sync_cls, async_cls = bound_clients(session_path=session_dir)
    built: list[Client | AsyncClient] = []

    def make(handler: Handler) -> Client | AsyncClient:
        cls = sync_cls if request.param == "Client" else async_cls
        client = build_client(cls, handler=handler, logged_in=False, clock=clock)
        built.append(client)
        support.call(client, "login")
        return client

    yield make
    for client in built:
        http = client._state.http
        if isinstance(http, httpx2.Client):
            http.close()
        else:
            asyncio.run(http.aclose())


def file_pair(session_file: Path) -> tuple[str | None, str | None]:
    record = store.decode(session_file.read_bytes())
    assert record is not None
    return record.access_token, record.refresh_token


class Running:
    """One call running on its own thread; ``join`` returns its result or what it raised."""

    def __init__(self, call: Callable[[], object]) -> None:
        self._result: object = None
        self._thread = threading.Thread(target=self._run, args=(call,), daemon=True)
        self._thread.start()

    def _run(self, call: Callable[[], object]) -> None:
        try:
            self._result = call()
        except Exception as error:  # the case asserts on every result
            self._result = error

    def alive(self) -> bool:
        return self._thread.is_alive()

    def join(self) -> object:
        self._thread.join(WAIT_SECONDS)
        assert not self._thread.is_alive(), "a sharer thread deadlocked"
        return self._result


def sync_clients(
    session_dir: Path, clock: FakeClock, handler: Handler
) -> tuple[GuardedClient, GuardedClient]:
    cls = bound_clients(session_path=session_dir)[0]
    first, second = (
        build_client(cls, handler=handler, logged_in=False, clock=clock) for _ in range(2)
    )
    first.login()
    second.login()
    return first, second


def close_sync(*clients: Client | AsyncClient) -> None:
    for client in clients:
        cast("httpx2.Client", client._state.http).close()


async def async_clients(
    session_dir: Path, clock: FakeClock, handler: AsyncHandler
) -> tuple[AsyncGuardedClient, AsyncGuardedClient]:
    clients = tuple(async_guarded_client(handler, session_path=session_dir) for _ in range(2))
    for client in clients:
        set_clock(client._state, clock)
        await client.login()
    return clients[0], clients[1]


async def close_async(*clients: AsyncGuardedClient) -> None:
    for client in clients:
        await cast("httpx2.AsyncClient", client._state.http).aclose()


# AC-001-2: two Clients on two threads, and two AsyncClients on one loop, rotate once


def test_two_clients_on_two_threads_refreshing_at_once_rotate_once(
    session_dir: Path, session_file: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN two clients logged in from one file, the first refresh held until both entered
    # their renewal
    endpoint = TokenEndpoint(hold_arrivals=2)
    first, second = sync_clients(session_dir, clock, endpoint.handle)
    arrive_on_refresh(monkeypatch, endpoint)
    try:
        # WHEN both refresh at once
        barrier = threading.Barrier(2)

        def released(client: Client) -> Callable[[], object]:
            def call() -> object:
                barrier.wait(WAIT_SECONDS)
                return client.refresh_token()

            return call

        results = [Running(released(first)), Running(released(second))]
        outcomes = [running.join() for running in results]

        # THEN one refresh, both return None, both use the new pair, and the file holds it
        counts = endpoint.counts()
        assert outcomes == [None, None]
        assert not counts.hold_timed_out
        assert (counts.refreshes, counts.refused) == (1, 0)
        assert file_pair(session_file) == rotated_pair(1)
        assert first.fetch_sample() == second.fetch_sample() == SAMPLE_ANSWER
        assert endpoint.counts().sample_authorizations == (FIRST, FIRST)
    finally:
        close_sync(first, second)


def test_two_async_clients_on_one_loop_refreshing_at_once_rotate_once(
    session_dir: Path, session_file: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = TokenEndpoint(hold_arrivals=2)

    async def main() -> list[object]:
        first, second = await async_clients(session_dir, clock, endpoint.handle_async)
        arrive_on_refresh(monkeypatch, endpoint)
        try:
            outcomes = await asyncio.wait_for(
                asyncio.gather(first.refresh_token(), second.refresh_token()), WAIT_SECONDS
            )
            samples = [await first.fetch_sample(), await second.fetch_sample()]
            return [*outcomes, *samples]
        finally:
            await close_async(first, second)

    results = asyncio.run(main())

    counts = endpoint.counts()
    assert results == [None, None, SAMPLE_ANSWER, SAMPLE_ANSWER]
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert file_pair(session_file) == rotated_pair(1)
    assert counts.sample_authorizations == (FIRST, FIRST)


# AC-001-2b: B's call waits while A renews, then takes A's pair and sends nothing


def test_a_pair_saved_while_the_call_waited_is_taken_with_no_refresh_on_threads(
    session_dir: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN A inside its refresh, holding the session file, and B's call started meanwhile
    endpoint = TokenEndpoint()
    gate = RefreshGate(endpoint)
    first, second = sync_clients(session_dir, clock, gate.handle)
    entries = observe_renew(monkeypatch, second._state)
    try:
        renewing = Running(first.refresh_token)
        assert gate.entered.wait(WAIT_SECONDS)
        waiting = Running(second.refresh_token)
        assert entries.entered.wait(WAIT_SECONDS)
        assert waiting.alive()

        # WHEN A's refresh is answered
        gate.release.set()
        outcomes = [renewing.join(), waiting.join()]

        # THEN B took A's pair in one renewal with no refresh of its own, and uses it
        counts = endpoint.counts()
        assert outcomes == [None, None]
        assert not gate.timed_out
        assert (counts.refreshes, counts.refused) == (1, 0)
        assert entries.count == 1
        assert second.fetch_sample() == SAMPLE_ANSWER
        assert endpoint.counts().sample_authorizations == (FIRST,)
    finally:
        close_sync(first, second)


def test_a_pair_saved_while_the_call_waited_is_taken_with_no_refresh_on_one_loop(
    session_dir: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = TokenEndpoint()
    gate = RefreshGate(endpoint)

    async def main() -> tuple[list[object], bool, int, object]:
        first, second = await async_clients(session_dir, clock, gate.handle_async)
        entries = observe_renew(monkeypatch, second._state)
        try:
            renewing = asyncio.ensure_future(first.refresh_token())
            assert await asyncio.to_thread(gate.entered.wait, WAIT_SECONDS)
            waiting = asyncio.ensure_future(second.refresh_token())
            assert await asyncio.to_thread(entries.entered.wait, WAIT_SECONDS)
            still_waiting = not waiting.done()
            gate.release.set()
            outcomes = await asyncio.wait_for(asyncio.gather(renewing, waiting), WAIT_SECONDS)
            return list(outcomes), still_waiting, entries.count, await second.fetch_sample()
        finally:
            await close_async(first, second)

    outcomes, still_waiting, renews, sample = asyncio.run(main())

    counts = endpoint.counts()
    assert outcomes == [None, None]
    assert still_waiting
    assert not gate.timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert renews == 1
    assert sample == SAMPLE_ANSWER
    assert counts.sample_authorizations == (FIRST,)


# AC-001-2c: A renewed before B's call started, so B refreshes once from the file's pair


def test_a_pair_saved_before_the_call_started_is_refreshed_from(
    make_client: MakeClient, session_file: Path, clock: FakeClock
) -> None:
    # GIVEN A renewed and saved, then time moved on
    endpoint = TokenEndpoint()
    first, second = make_client(endpoint.handle), make_client(endpoint.handle)
    assert support.call(first, "refresh_token") is None
    clock.sleep(LATER)

    # WHEN B refreshes
    result = support.call(second, "refresh_token")

    # THEN one more refresh, sent with the file's refresh token (the endpoint refuses any
    # other), and the file and B's next request hold what it returned
    counts = endpoint.counts()
    assert result is None
    assert (counts.refreshes, counts.refused) == (2, 0)
    assert file_pair(session_file) == rotated_pair(2)
    assert support.call(second, "fetch_sample") == SAMPLE_ANSWER
    assert endpoint.counts().sample_authorizations == (SECOND,)


# AC-001-3f, second half: a client that raised is renewed from a pair a sharer saved


def test_after_full_login_a_pair_another_sharer_saved_is_refreshed_from(
    make_client: MakeClient, session_file: Path, clock: FakeClock
) -> None:
    # GIVEN B raised the full-login exception, then A saved a new pair, then time moved on
    endpoint = TokenEndpoint(refusing=True)
    first, second = make_client(endpoint.handle), make_client(endpoint.handle)
    with pytest.raises(FullLoginRequiredError):
        support.call(second, "refresh_token")
    endpoint.set_refusing(False)
    assert support.call(first, "refresh_token") is None
    clock.sleep(LATER)

    # WHEN B refreshes
    result = support.call(second, "refresh_token")

    # THEN B renewed from A's pair, as AC-001-2c does, and returned None
    counts = endpoint.counts()
    assert result is None
    assert (counts.refreshes, counts.refused) == (2, 1)
    assert file_pair(session_file) == rotated_pair(2)
    assert support.call(second, "fetch_sample") == SAMPLE_ANSWER
    assert endpoint.counts().sample_authorizations == (SECOND,)


# AC-001-5: the event loop runs other tasks while the call waits


def test_other_tasks_run_while_an_async_refresh_waits_on_the_token_endpoint(
    session_dir: Path,
) -> None:
    # GIVEN an AsyncClient whose refresh handler waits on an event another task sets
    endpoint = TokenEndpoint()

    async def main() -> list[str]:
        entered, release = asyncio.Event(), asyncio.Event()
        order: list[str] = []

        async def gated(request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST":
                entered.set()
                await release.wait()
            return endpoint.handle(request)

        client = async_guarded_client(gated, session_path=session_dir)
        try:
            await client.login()

            async def other() -> None:
                await entered.wait()
                order.append("other task")
                release.set()

            async def refresh() -> None:
                await client.refresh_token()
                order.append("refresh_token")

            # WHEN the refresh and the other task run on the loop
            await asyncio.wait_for(asyncio.gather(refresh(), other()), WAIT_SECONDS)
            return order
        finally:
            await close_async(client)

    # THEN the other task ran while the refresh waited, and then the refresh completed
    assert asyncio.run(main()) == ["other task", "refresh_token"]
    assert endpoint.counts().refreshes == 1


def test_other_tasks_run_while_an_async_refresh_waits_on_a_held_session_file(
    session_dir: Path, session_file: Path
) -> None:
    # GIVEN another sharer, a Client, holding the session file's locks, and an AsyncClient on
    # a clock whose waits yield to the loop
    endpoint = TokenEndpoint()
    holder = build_client(
        bound_clients(session_path=session_dir)[0], handler=endpoint.handle, logged_in=False
    )
    clock = support.YieldingClock()

    async def main() -> tuple[int, bool, object]:
        client = async_guarded_client(endpoint.handle_async, session_path=session_dir)
        set_clock(client._state, clock)
        try:
            await client.login()
            clock.waits.clear()
            held = support.run_on(holder, lambda _: store.locked(session_file))
            try:
                # WHEN the call waits for the file
                call = asyncio.ensure_future(client.refresh_token())
                ticks = 0
                deadline = time.monotonic() + WAIT_SECONDS
                while len(clock.waits) < POLLS_WHILE_HELD and time.monotonic() < deadline:
                    await asyncio.sleep(0)
                    ticks += 1
                waiting = not call.done()
            finally:
                held.release()
            return ticks, waiting, await asyncio.wait_for(call, WAIT_SECONDS)
        finally:
            await close_async(client)

    try:
        ticks, waiting, result = asyncio.run(main())
    finally:
        close_sync(holder)

    # THEN another task ran again and again while the call polled the held lock, and once
    # the file was released the call refreshed and returned None
    assert waiting
    assert clock.waits == [store.LOCK_RETRY_SECONDS] * len(clock.waits)
    assert len(clock.waits) >= POLLS_WHILE_HELD
    assert ticks >= POLLS_WHILE_HELD
    assert result is None
    assert endpoint.counts().refreshes == 1
