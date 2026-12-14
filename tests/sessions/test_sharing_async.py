"""One rotation however a session file is shared by coroutines on one event loop.

Every sharer is an ``AsyncGuardedClient`` storing its session in one file under ``tmp_path``,
answered by one ``TokenEndpoint``'s async handler, which waits for its hold on the event loop
instead of blocking it. The first refresh is held until the other calls have entered their
renewal, so the coroutines are shown to overlap; every await is bounded.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TypeVar, cast

import httpx2
import pytest

from greenrobin_stocks import FullLoginRequiredError, LoginKind
from greenrobin_stocks._sessions import locking
from tests.harness import FakeClock, build_client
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
from tests.sessions.renewal_support import AsyncGuardedClient, async_guarded_client, bound_clients

pytestmark = pytest.mark.unit

_T = TypeVar("_T")

START = FakeClock().now()
LIFETIME = 3600
# The concurrent calls on one AsyncClient (more than two), and the lock-file polls
# the event-loop test lets pass while it holds the file.
CONCURRENT_CALLS = 8
POLLS_WHILE_HELD = 3

OLD = bearer(INITIAL_PAIR[0])
NEW = bearer(rotated_pair(1)[0])


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def write_session(session_file: Path) -> None:
    """The shared file: the initial pair, issued at the clients' start time for ``LIFETIME``."""
    support.write_session_file(
        session_file, support.saved_record(issued_at=START, expires_in=LIFETIME)
    )


def run_clients(
    endpoint: TokenEndpoint,
    session_dir: Path,
    count: int,
    body: Callable[[list[AsyncGuardedClient]], Awaitable[_T]],
) -> _T:
    """Run ``body`` on one event loop with ``count`` logged-out clients on the shared file."""

    async def main() -> _T:
        clients = [
            async_guarded_client(endpoint.handle_async, session_path=session_dir)
            for _ in range(count)
        ]
        try:
            return await asyncio.wait_for(body(clients), WAIT_SECONDS)
        finally:
            for client in clients:
                await cast("httpx2.AsyncClient", client._state.http).aclose()

    return asyncio.run(main())


def expire_by_clock(*clients: AsyncGuardedClient) -> None:
    for client in clients:
        cast("FakeClock", client._state.clock).sleep(LIFETIME + 1)


async def fetch_all(clients: list[AsyncGuardedClient]) -> list[object]:
    """Every client's guarded call, run concurrently; each result, or what it raised."""
    return await asyncio.gather(
        *(client.fetch_sample() for client in clients), return_exceptions=True
    )


# Two AsyncClients on one loop, both expired


def test_two_async_clients_on_one_loop_expired_rotate_once(
    session_dir: Path, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN two clients logged in from one file, both past expiry, the refresh held until
    # both have entered their renewal
    endpoint = TokenEndpoint(hold_arrivals=2)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)

    async def body(clients: list[AsyncGuardedClient]) -> list[object]:
        for client in clients:
            await client.login()
        expire_by_clock(*clients)
        # WHEN both make a guarded call concurrently
        return await fetch_all(clients)

    results = run_clients(endpoint, session_dir, 2, body)

    # THEN one refresh, and both calls return with the new token
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (NEW, NEW)


# Many calls on one AsyncClient


def many_calls(
    endpoint: TokenEndpoint, session_dir: Path, *, expire: Callable[[AsyncGuardedClient], None]
) -> list[object]:
    """``CONCURRENT_CALLS`` concurrent guarded calls on one client, after ``expire``."""

    async def body(clients: list[AsyncGuardedClient]) -> list[object]:
        (client,) = clients
        await client.login()
        expire(client)
        return await fetch_all([client] * CONCURRENT_CALLS)

    return run_clients(endpoint, session_dir, 1, body)


def test_many_concurrent_calls_on_one_expired_async_client_rotate_once(
    session_dir: Path, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN one client past expiry, the refresh held until every call entered its renewal
    endpoint = TokenEndpoint(hold_arrivals=CONCURRENT_CALLS)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)

    # WHEN many guarded calls run concurrently
    results = many_calls(endpoint, session_dir, expire=expire_by_clock)

    # THEN one refresh, and every call's request carries the new token
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER] * CONCURRENT_CALLS
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (NEW,) * CONCURRENT_CALLS


def test_many_concurrent_calls_after_a_401_rotate_once_and_send_the_old_token_once(
    session_dir: Path, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN one client not expired by its clock whose old token Robinhood refuses, the refresh
    # held until every call entered its renewal
    endpoint = TokenEndpoint(hold_arrivals=CONCURRENT_CALLS)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)

    # WHEN many guarded calls run concurrently
    results = many_calls(endpoint, session_dir, expire=lambda _: endpoint.expire())

    # THEN one 401 and one refresh: the first call is resent with the new token, and the others,
    # finding the refused pair stale, renew before they send and go out with the new token
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER] * CONCURRENT_CALLS
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused, counts.unauthorized) == (1, 0, 1)
    assert counts.sample_authorizations == (OLD,) + (NEW,) * CONCURRENT_CALLS


def test_a_refused_refresh_makes_every_concurrent_call_raise_after_one_refresh(
    session_dir: Path, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN one expired client, and an endpoint that refuses the one refresh it is held for
    endpoint = TokenEndpoint(refusing=True, hold_arrivals=CONCURRENT_CALLS)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)

    # WHEN many guarded calls run concurrently
    results = many_calls(endpoint, session_dir, expire=expire_by_clock)

    # THEN every call raises the full-login exception, after still one refresh, and no
    # call's own request was sent
    counts = endpoint.counts()
    assert all(isinstance(result, FullLoginRequiredError) for result in results), results
    assert len(results) == CONCURRENT_CALLS
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused, counts.logins) == (0, 1, 0)
    assert counts.sample_authorizations == ()


# Coroutines: concurrent login() on one refused stored session


def test_concurrent_async_logins_on_a_refused_stored_session_rotate_once(
    session_dir: Path, session_file: Path
) -> None:
    # GIVEN a stored session whose check is refused 401, each check answered only once
    # both clients' checks have arrived, so both loaded the old pair before either 401
    endpoint = TokenEndpoint(expired=True)
    endpoint.hold_checks(2)
    write_session(session_file)

    async def body(clients: list[AsyncGuardedClient]) -> list[object]:
        # WHEN both call login() concurrently
        logins = await asyncio.gather(*(client.login() for client in clients))
        kinds = [(await client.get_login_state()).kind for client in clients]
        return [*logins, *kinds, *(await fetch_all(clients))]

    results = run_clients(endpoint, session_dir, 2, body)

    # THEN both checks were refused, yet one refresh, no login, verification or approval
    # request, and both are logged in from the stored session with the new pair
    counts = endpoint.counts()
    assert (
        results
        == [None, None, LoginKind.STORED_SESSION, LoginKind.STORED_SESSION] + [SAMPLE_ANSWER] * 2
    )
    assert not counts.hold_timed_out
    assert counts.checks_refused == 2
    assert (counts.refreshes, counts.refused, counts.logins) == (1, 0, 0)
    assert counts.unexpected == ()
    assert counts.sample_authorizations == (NEW, NEW)


# The event loop runs other tasks while a call waits on the file lock


def test_other_tasks_run_while_an_async_call_waits_on_the_held_session_file(
    session_dir: Path, session_file: Path
) -> None:
    # GIVEN another sharer, a Client, holding the session file's locks, and an expired
    # AsyncClient on a clock whose waits yield to the loop
    endpoint = TokenEndpoint()
    write_session(session_file)
    holder = build_client(
        bound_clients(session_path=session_dir)[0], handler=endpoint.handle, logged_in=False
    )
    clock = support.YieldingClock()

    async def main() -> tuple[int, bool, object]:
        client = async_guarded_client(endpoint.handle_async, session_path=session_dir)
        client._state.set_clock(clock)
        try:
            await client.login()
            clock.sleep(LIFETIME + 1)
            clock.waits.clear()
            held = support.run_on(holder, lambda _: locking.locked(session_file))
            try:
                # WHEN the AsyncClient's call waits for the file
                call = asyncio.ensure_future(client.fetch_sample())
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
            await cast("httpx2.AsyncClient", client._state.http).aclose()

    try:
        ticks, waiting, result = asyncio.run(main())
    finally:
        cast("httpx2.Client", holder._state.http).close()

    # THEN another task ran again and again while the call polled the held lock, and once
    # the file was released the call renewed and returned
    assert waiting
    assert clock.waits == [locking.LOCK_RETRY_SECONDS] * len(clock.waits)
    assert len(clock.waits) >= POLLS_WHILE_HELD
    assert ticks >= POLLS_WHILE_HELD
    assert result == SAMPLE_ANSWER
    assert endpoint.counts().refreshes == 1
