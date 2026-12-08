"""The keep-alive among sharers of one session file: one rotation, adoption, the loop kept free.

Every sharer is a guarded client with keep-alive age ``AGE``, storing its session in one file
under ``tmp_path``, logged in from that file, answered by one ``TokenEndpoint`` that rotates the
pair and refuses a used refresh token, counting refreshes across all of them. The clients of a
case share one fake clock (set through ``_core``'s clock setter), so every issue time and every
hook's now sit on one time line. The file's pair is older than the age and not expired, so
only the keep-alive renews it. Overlap is shown, not hoped for: the first refresh is held at
the endpoint until both sharers have entered their renewal; every wait and join is bounded.
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.renewal import KEEP_ALIVE_RETRY_SECONDS
from tests.harness import FakeClock, Handler, build_client
from tests.sessions import support
from tests.sessions.cross_process import (
    INITIAL_PAIR,
    SAMPLE_ANSWER,
    WAIT_SECONDS,
    TokenEndpoint,
    arrive_on_renew,
    bearer,
    rotated_pair,
)
from tests.sessions.renewal_support import (
    AsyncGuardedClient,
    AsyncHandler,
    GuardedClient,
    async_guarded_client,
    bound_clients,
)
from tests.sessions.test_refresh_token_sharing import Running, close_async, close_sync

pytestmark = pytest.mark.unit

AGE = 3600
EXPIRES_IN = 86400
# The calls on one client that wait for the lock behind a keep-alive refresh.
CONCURRENT_CALLS = 4
BUSY = {"detail": "synthetic: busy"}
RENEWAL_LOGGER = "greenrobin_stocks._sessions.renewal"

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
    """The shared file: the endpoint's initial pair, older than the age and not expired."""
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=clock.now() - (AGE + 1), expires_in=EXPIRES_IN),
    )


@pytest.fixture(params=["Client", "AsyncClient"])
def make_client(
    request: pytest.FixtureRequest, session_dir: Path, clock: FakeClock
) -> Iterator[MakeClient]:
    """Build guarded clients of the run's kind, logged in from the shared file, on one clock.

    An ``AsyncClient`` built here is driven one call at a time, each on a new event loop.
    """
    sync_cls, async_cls = bound_clients(session_path=session_dir, keep_alive_age=AGE)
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


def sync_clients(
    session_dir: Path, clock: FakeClock, handler: Handler
) -> tuple[GuardedClient, GuardedClient]:
    cls = bound_clients(session_path=session_dir, keep_alive_age=AGE)[0]
    first, second = (
        build_client(cls, handler=handler, logged_in=False, clock=clock) for _ in range(2)
    )
    first.login()
    second.login()
    return first, second


async def async_clients(
    session_dir: Path, clock: FakeClock, handler: AsyncHandler
) -> tuple[AsyncGuardedClient, AsyncGuardedClient]:
    clients = tuple(
        async_guarded_client(handler, session_path=session_dir, keep_alive_age=AGE)
        for _ in range(2)
    )
    for client in clients:
        set_clock(client._state, clock)
        await client.login()
    return clients[0], clients[1]


# Two Clients on two threads, and two AsyncClients on one loop, rotate once


def test_two_clients_on_two_threads_calling_at_once_on_an_old_pair_rotate_once(
    session_dir: Path, session_file: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN two clients logged in from one old pair, the first refresh held until both entered
    # their renewal
    endpoint = TokenEndpoint(hold_arrivals=2)
    first, second = sync_clients(session_dir, clock, endpoint.handle)
    arrive_on_renew(monkeypatch, endpoint)
    try:
        # WHEN both make a guarded call at once
        outcomes = [Running(first.fetch_sample), Running(second.fetch_sample)]
        results = [running.join() for running in outcomes]

        # THEN one refresh, and both requests carry the new access token
        counts = endpoint.counts()
        assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
        assert not counts.hold_timed_out
        assert (counts.refreshes, counts.refused) == (1, 0)
        assert counts.sample_authorizations == (FIRST, FIRST)
        assert file_pair(session_file) == rotated_pair(1)
    finally:
        close_sync(first, second)


def test_two_async_clients_on_one_loop_calling_at_once_on_an_old_pair_rotate_once(
    session_dir: Path, session_file: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = TokenEndpoint(hold_arrivals=2)

    async def main() -> list[object]:
        first, second = await async_clients(session_dir, clock, endpoint.handle_async)
        arrive_on_renew(monkeypatch, endpoint)
        try:
            return list(
                await asyncio.wait_for(
                    asyncio.gather(first.fetch_sample(), second.fetch_sample()), WAIT_SECONDS
                )
            )
        finally:
            await close_async(first, second)

    results = asyncio.run(main())

    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (FIRST, FIRST)
    assert file_pair(session_file) == rotated_pair(1)


# B holds the pair A replaced; the file's pair is younger than B's age: B adopts it


def test_a_sharer_holding_a_replaced_old_pair_adopts_the_file_s_younger_pair_with_no_refresh(
    make_client: MakeClient,
) -> None:
    # GIVEN A renewed by the keep-alive, and B still holding the old pair A replaced
    endpoint = TokenEndpoint()
    first, second = make_client(endpoint.handle), make_client(endpoint.handle)
    assert support.call(first, "fetch_sample") == SAMPLE_ANSWER
    assert endpoint.counts().refreshes == 1

    # WHEN B makes a guarded call
    assert support.call(second, "fetch_sample") == SAMPLE_ANSWER

    # THEN B took the file's pair: no refresh of its own, and its request carries A's token
    counts = endpoint.counts()
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (FIRST, FIRST)


# The same, with the file's pair itself older than B's age: one refresh from it


def test_a_sharer_adopting_a_pair_itself_older_than_its_age_refreshes_once_from_it(
    make_client: MakeClient, session_file: Path, clock: FakeClock
) -> None:
    # GIVEN A renewed by the keep-alive, then the clock moved past that pair's age
    endpoint = TokenEndpoint()
    first, second = make_client(endpoint.handle), make_client(endpoint.handle)
    assert support.call(first, "fetch_sample") == SAMPLE_ANSWER
    clock.sleep(AGE + 1)

    # WHEN B, still holding the old pair, makes a guarded call
    assert support.call(second, "fetch_sample") == SAMPLE_ANSWER

    # THEN B sent exactly one refresh, with the file's refresh token (the endpoint refuses any
    # other), and its request carries the pair that refresh returned
    counts = endpoint.counts()
    assert (counts.refreshes, counts.refused) == (2, 0)
    assert counts.sample_authorizations == (FIRST, SECOND)
    assert file_pair(session_file) == rotated_pair(2)


# A keep-alive refresh answered 503 holds no lock: the sharers still rotate once between them


def test_a_keep_alive_refresh_answered_503_leaves_the_sharers_one_rotation(
    make_client: MakeClient, session_file: Path, clock: FakeClock
) -> None:
    # GIVEN two sharers of the old pair, and an endpoint whose first refresh is answered 503
    endpoint = TokenEndpoint()
    busy = [True]

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and busy[0]:
            busy[0] = False
            return httpx2.Response(503, json={"detail": "synthetic: busy"})
        return endpoint.handle(request)

    first, second = make_client(handler), make_client(handler)

    # WHEN A's call meets the 503, then B calls, then A calls again once A's wait has passed
    results = [support.call(first, "fetch_sample"), support.call(second, "fetch_sample")]
    clock.sleep(KEEP_ALIVE_RETRY_SECONDS)
    results.append(support.call(first, "fetch_sample"))

    # THEN A's first request went out with the old pair, B renewed it once, and A took B's pair
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER] * 3
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (bearer(INITIAL_PAIR[0]), FIRST, FIRST)
    assert file_pair(session_file) == rotated_pair(1)


# The event loop runs other tasks while a keep-alive refresh waits


def test_other_tasks_run_while_an_async_keep_alive_refresh_waits_on_the_token_endpoint(
    session_dir: Path, clock: FakeClock
) -> None:
    # GIVEN an AsyncClient on an old pair, whose refresh handler waits on an event another
    # task sets
    endpoint = TokenEndpoint()

    async def main() -> list[str]:
        entered, release = asyncio.Event(), asyncio.Event()
        order: list[str] = []

        async def gated(request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST":
                entered.set()
                await release.wait()
            return endpoint.handle(request)

        client = async_guarded_client(gated, session_path=session_dir, keep_alive_age=AGE)
        set_clock(client._state, clock)
        try:
            await client.login()

            async def other() -> None:
                await entered.wait()
                order.append("other task")
                release.set()

            async def call() -> None:
                assert await client.fetch_sample() == SAMPLE_ANSWER
                order.append("fetch_sample")

            # WHEN the call and the other task run on the loop
            await asyncio.wait_for(asyncio.gather(call(), other()), WAIT_SECONDS)
            return order
        finally:
            await close_async(client)

    # THEN the other task ran while the refresh waited, and then the call completed
    assert asyncio.run(main()) == ["other task", "fetch_sample"]
    counts = endpoint.counts()
    assert counts.refreshes == 1
    assert counts.sample_authorizations == (FIRST,)


# Calls already waiting for the lock behind a keep-alive refresh answered 429 send none


class Arrivals:
    """Counts the renewals that began; ``all_in`` is set once ``count`` of them have."""

    def __init__(self, count: int) -> None:
        self._count = count
        self._seen = 0
        self._guard = threading.Lock()
        self.all_in = threading.Event()

    def arrive(self) -> None:
        with self._guard:
            self._seen += 1
            if self._seen >= self._count:
                self.all_in.set()


def keep_alive_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == RENEWAL_LOGGER and record.levelno == logging.WARNING
    ]


def test_threads_waiting_behind_a_keep_alive_refresh_answered_429_send_no_refresh(
    session_dir: Path,
    session_file: Path,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN one client on the old pair, whose first refresh is answered 429 only once every
    # call has passed the keep-alive's check and entered its renewal
    endpoint = TokenEndpoint()
    arrivals = Arrivals(CONCURRENT_CALLS)
    posts: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST":
            posts.append(str(request.url))
            arrivals.all_in.wait(WAIT_SECONDS)
            return httpx2.Response(429, json=BUSY)
        return endpoint.handle(request)

    cls = bound_clients(session_path=session_dir, keep_alive_age=AGE)[0]
    client = build_client(cls, handler=handler, logged_in=False, clock=clock)
    try:
        client.login()
        arrive_on_renew(monkeypatch, arrivals)

        # WHEN several threads make a guarded call on it at once
        with caplog.at_level(logging.WARNING, logger=RENEWAL_LOGGER):
            running = [Running(client.fetch_sample) for _ in range(CONCURRENT_CALLS)]
            results = [call.join() for call in running]
    finally:
        close_sync(client)

    # THEN one refresh in all, one WARNING, and every call went out with the old pair
    assert arrivals.all_in.is_set()
    assert results == [SAMPLE_ANSWER] * CONCURRENT_CALLS
    assert len(posts) == 1
    assert len(keep_alive_warnings(caplog)) == 1
    assert endpoint.counts().sample_authorizations == (bearer(INITIAL_PAIR[0]),) * CONCURRENT_CALLS
    assert file_pair(session_file) == INITIAL_PAIR


def test_tasks_waiting_behind_a_keep_alive_refresh_answered_429_send_no_refresh(
    session_dir: Path,
    session_file: Path,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN the same, on one AsyncClient whose handler waits off the event loop
    endpoint = TokenEndpoint()
    arrivals = Arrivals(CONCURRENT_CALLS)
    posts: list[str] = []

    async def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST":
            posts.append(str(request.url))
            await asyncio.to_thread(arrivals.all_in.wait, WAIT_SECONDS)
            return httpx2.Response(429, json=BUSY)
        return endpoint.handle(request)

    async def main() -> list[object]:
        client = async_guarded_client(handler, session_path=session_dir, keep_alive_age=AGE)
        set_clock(client._state, clock)
        try:
            await client.login()
            arrive_on_renew(monkeypatch, arrivals)
            # WHEN several tasks make a guarded call on it at once
            calls = (client.fetch_sample() for _ in range(CONCURRENT_CALLS))
            return list(await asyncio.wait_for(asyncio.gather(*calls), WAIT_SECONDS))
        finally:
            await close_async(client)

    with caplog.at_level(logging.WARNING, logger=RENEWAL_LOGGER):
        results = asyncio.run(main())

    # THEN one refresh in all, one WARNING, and every call went out with the old pair
    assert arrivals.all_in.is_set()
    assert results == [SAMPLE_ANSWER] * CONCURRENT_CALLS
    assert len(posts) == 1
    assert len(keep_alive_warnings(caplog)) == 1
    assert endpoint.counts().sample_authorizations == (bearer(INITIAL_PAIR[0]),) * CONCURRENT_CALLS
    assert file_pair(session_file) == INITIAL_PAIR
