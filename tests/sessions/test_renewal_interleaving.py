"""A logout or a login while a renewal waits for Robinhood wins over that renewal's result.

The renewal is real: a guarded call is answered 401, and its refresh reaches the endpoint,
which holds it until the test has logged the client out, or in from other tokens, on another
thread (``Client``) or task (``AsyncClient``). Then the refresh is answered, accepted or
refused. A second ``login`` started while a login's own renewal is held waits for that login
to end. Every token is synthetic (``support``, ``renewal_support``).
"""

import asyncio
import contextlib
import contextvars
import errno
import logging
import threading
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import LoginState
from greenrobin_stocks._sessions import locking, store, wire
from greenrobin_stocks._sessions.state import SessionState
from tests.harness import CLIENT_KINDS, build_client
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    SAMPLE_URL,
    AsyncGuardedClient,
    GuardedClient,
    async_guarded_client,
    bound_clients,
    refresh_answer,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    refuse_prompts,
    saved_record,
    write_session_file,
)

pytestmark = pytest.mark.unit

# How long a test waits for the held refresh or for the renewing call, in seconds.
WAIT_SECONDS = 20.0
SAMPLE_ANSWER = {"ok": True}
RENEWAL_LOGGER = "greenrobin_stocks._sessions.renewal"


class HeldRefresh:
    """Holds each refresh until released; answers the sample GET 200 for a pair a test gives."""

    def __init__(self, *, accept: bool) -> None:
        self.accept = accept
        self.arrived = threading.Event()
        self.release = threading.Event()

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and str(request.url) == wire.TOKEN_URL:
            self.arrived.set()
            assert self.release.wait(WAIT_SECONDS)
            return self._refresh_answer()
        return self._sample_answer(request)

    async def handle_async(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and str(request.url) == wire.TOKEN_URL:
            self.arrived.set()
            assert await asyncio.to_thread(self.release.wait, WAIT_SECONDS)
            return self._refresh_answer()
        return self._sample_answer(request)

    def _refresh_answer(self) -> httpx2.Response:
        if self.accept:
            return httpx2.Response(200, json=refresh_answer())
        return httpx2.Response(400, json={"error": "invalid_grant"})

    @staticmethod
    def _sample_answer(request: httpx2.Request) -> httpx2.Response:
        accepted = {f"Bearer {NEW_ACCESS_TOKEN}", f"Bearer {OTHER_ACCESS_TOKEN}"}
        if str(request.url) == SAMPLE_URL and request.headers.get("Authorization") in accepted:
            return httpx2.Response(200, json=SAMPLE_ANSWER)
        return httpx2.Response(401, json={"detail": "synthetic: token refused"})


PLANTED_TOKENS = {
    "access_token": PLANTED_ACCESS_TOKEN,
    "refresh_token": PLANTED_REFRESH_TOKEN,
    "device_token": PLANTED_DEVICE_TOKEN,
}
OTHER_TOKENS = {
    "access_token": OTHER_ACCESS_TOKEN,
    "refresh_token": OTHER_REFRESH_TOKEN,
    "device_token": PLANTED_DEVICE_TOKEN,
}


def interleave(
    kind: str, held: HeldRefresh, settings: dict[str, Any], during: str, **arguments: Any
) -> GuardedClient | AsyncGuardedClient:
    """Log in from the planted tokens, start a guarded call, and call ``during`` while it renews.

    Returns the client once the guarded call has ended, whichever way it ended.
    """
    if kind == "Client":
        return _interleave_sync(held, settings, during, arguments)
    return asyncio.run(_interleave_async(held, settings, during, arguments))


def _interleave_sync(
    held: HeldRefresh, settings: dict[str, Any], during: str, arguments: dict[str, Any]
) -> GuardedClient:
    client = build_client(bound_clients(**settings)[0], handler=held.handle, logged_in=False)
    client.login_with_tokens(**PLANTED_TOKENS)

    def call() -> None:
        # The call may fail once the session is gone; the end state is what the case checks.
        with contextlib.suppress(Exception):
            client.fetch_sample()

    renewing = threading.Thread(target=call)
    renewing.start()
    try:
        assert held.arrived.wait(WAIT_SECONDS)
        getattr(client, during)(**arguments)
    finally:
        held.release.set()
        renewing.join(WAIT_SECONDS)
    assert not renewing.is_alive()
    http = client._state.http
    assert isinstance(http, httpx2.Client)
    http.close()
    return client


async def _interleave_async(
    held: HeldRefresh, settings: dict[str, Any], during: str, arguments: dict[str, Any]
) -> AsyncGuardedClient:
    client = async_guarded_client(held.handle_async, **settings)
    await client.login_with_tokens(**PLANTED_TOKENS)
    renewing = asyncio.create_task(client.fetch_sample())
    try:
        assert await asyncio.to_thread(held.arrived.wait, WAIT_SECONDS)
        await getattr(client, during)(**arguments)
    finally:
        held.release.set()
        await asyncio.wait_for(asyncio.gather(renewing, return_exceptions=True), WAIT_SECONDS)
    http = client._state.http
    assert isinstance(http, httpx2.AsyncClient)
    await http.aclose()
    return client


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_logout_during_a_renewal_stays_logged_out_and_the_file_gets_the_new_pair(
    kind: str, tmp_path: Path
) -> None:
    # GIVEN a storing client whose renewal's refresh Robinhood accepts, once released
    held = HeldRefresh(accept=True)
    session_dir = tmp_path / "sessions"

    # WHEN the client logs out while the refresh is held
    client = interleave(kind, held, {"session_path": session_dir}, "logout")

    # THEN the client stays logged out, with no session and no Authorization header, and
    # the file holds the pair Robinhood rotated to, which a later login can use
    assert client._state.get(SessionState).current is None
    assert not client._state.logged_in
    assert "Authorization" not in client._state.headers()
    saved = store.decode((session_dir / "robinhood.session.json").read_bytes())
    assert saved is not None
    assert (saved.access_token, saved.refresh_token) == (NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN)


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_token_login_during_a_renewal_keeps_the_new_login_s_pair(
    kind: str, tmp_path: Path
) -> None:
    # GIVEN a client storing nothing, whose renewal's refresh Robinhood accepts, once released
    held = HeldRefresh(accept=True)
    settings = {"session_path": tmp_path / "sessions", "store_session": False}

    # WHEN the client logs in from other tokens while the refresh is held
    client = interleave(kind, held, settings, "login_with_tokens", **OTHER_TOKENS)

    # THEN the client holds the other login's pair, in its session and its header
    current = client._state.get(SessionState).current
    assert current is not None
    assert (current.record.access_token, current.record.refresh_token) == (
        OTHER_ACCESS_TOKEN,
        OTHER_REFRESH_TOKEN,
    )
    assert current.dead is None
    assert client._state.headers().get("Authorization") == f"Bearer {OTHER_ACCESS_TOKEN}"


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_logout_during_a_refused_renewal_leaves_no_session_marked_dead(
    kind: str, tmp_path: Path
) -> None:
    # GIVEN a client storing nothing, whose renewal's refresh Robinhood refuses, once released
    held = HeldRefresh(accept=False)
    settings = {"session_path": tmp_path / "sessions", "store_session": False}

    # WHEN the client logs out while the refresh is held
    client = interleave(kind, held, settings, "logout")

    # THEN the refusal doesn't bring the old session back as a dead one
    assert client._state.get(SessionState).current is None
    assert not client._state.logged_in
    assert "Authorization" not in client._state.headers()


@pytest.mark.parametrize("kind", CLIENT_KINDS)
@pytest.mark.parametrize(
    ("during", "arguments"),
    [("logout", {}), ("login_with_tokens", OTHER_TOKENS)],
    ids=["logout", "token login"],
)
def test_a_renewal_overtaken_by_a_logout_or_login_logs_no_renewal(
    kind: str,
    during: str,
    arguments: dict[str, str],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN a client storing nothing, whose renewal's refresh Robinhood accepts, once released
    # (a storing login would wait for the renewal's lock to save, so it couldn't overtake it)
    held = HeldRefresh(accept=True)
    settings = {"session_path": tmp_path / "sessions", "store_session": False}

    # WHEN the client logs out, or in from other tokens, while the refresh is held
    with caplog.at_level(logging.INFO, logger=RENEWAL_LOGGER):
        interleave(kind, held, settings, during, **arguments)

    # THEN no record says the session was renewed, since the client's session wasn't
    renewal_records = [r.getMessage() for r in caplog.records if r.name == RENEWAL_LOGGER]
    assert not [m for m in renewal_records if m.startswith("The session was renewed")]


# Two logins at once on one client


# How long the second login gets to end before the first one's refresh is answered. One that
# runs beside the first ends at once, its first file step failing; one that waits for the
# first doesn't end in it. A thread or task waiting for a lock shows nothing to wait on, so
# the wait is timed, and a runner that stalls the second login for longer can let a broken
# wait pass.
SETTLE_SECONDS = 0.5
SECOND_LOGIN: contextvars.ContextVar[bool] = contextvars.ContextVar("SECOND_LOGIN", default=False)
Outcome = BaseException | None


@pytest.fixture
def second_login_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the locks' directory step raise ``OSError`` in the second login only."""
    make_private_dirs = locking.make_private_dirs

    def failing(path: Path) -> None:
        if SECOND_LOGIN.get():
            raise OSError(errno.EACCES, "synthetic: directory refused")
        make_private_dirs(path)

    monkeypatch.setattr(locking, "make_private_dirs", failing)
    refuse_prompts(monkeypatch)


def two_logins(
    kind: str, held: HeldRefresh, settings: dict[str, Any]
) -> tuple[GuardedClient | AsyncGuardedClient, Outcome, Outcome]:
    """Start a login, and a second one on the same client while the first's refresh is held.

    Returns the client once both have ended, and how each ended: ``None`` or what it raised.
    """
    if kind == "Client":
        return _two_logins_sync(held, settings)
    return asyncio.run(_two_logins_async(held, settings))


def _two_logins_sync(
    held: HeldRefresh, settings: dict[str, Any]
) -> tuple[GuardedClient, Outcome, Outcome]:
    client = build_client(bound_clients(**settings)[0], handler=held.handle, logged_in=False)
    outcomes: dict[bool, Outcome] = {}

    def log_in(second: bool) -> None:
        SECOND_LOGIN.set(second)
        try:
            client.login()
        except Exception as error:
            outcomes[second] = error
        else:
            outcomes[second] = None

    first = threading.Thread(target=log_in, args=(False,))
    second = threading.Thread(target=log_in, args=(True,))
    first.start()
    try:
        assert held.arrived.wait(WAIT_SECONDS)
        second.start()
        second.join(SETTLE_SECONDS)
    finally:
        held.release.set()
        first.join(WAIT_SECONDS)
        if second.ident is not None:
            second.join(WAIT_SECONDS)
    assert not first.is_alive()
    assert not second.is_alive()
    http = client._state.http
    assert isinstance(http, httpx2.Client)
    http.close()
    return client, outcomes[False], outcomes[True]


async def _two_logins_async(
    held: HeldRefresh, settings: dict[str, Any]
) -> tuple[AsyncGuardedClient, Outcome, Outcome]:
    client = async_guarded_client(held.handle_async, **settings)

    async def log_in(second: bool) -> None:
        SECOND_LOGIN.set(second)
        await client.login()

    first = asyncio.create_task(log_in(False))
    tasks = [first]
    try:
        assert await asyncio.to_thread(held.arrived.wait, WAIT_SECONDS)
        second = asyncio.create_task(log_in(True))
        tasks.append(second)
        await asyncio.wait({second}, timeout=SETTLE_SECONDS)
    finally:
        held.release.set()
        ended = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), WAIT_SECONDS)
    http = client._state.http
    assert isinstance(http, httpx2.AsyncClient)
    await http.aclose()
    first_outcome, second_outcome = ended
    return client, first_outcome, second_outcome


@pytest.mark.parametrize("kind", CLIENT_KINDS)
@pytest.mark.usefixtures("second_login_fails")
def test_a_login_started_during_another_waits_for_it_and_its_failure_leaves_the_client_logged_out(
    kind: str, tmp_path: Path
) -> None:
    # GIVEN a session file whose pair a login must refresh, which Robinhood accepts once
    # released, and a second login whose first file step fails
    held = HeldRefresh(accept=True)
    session_dir = tmp_path / "sessions"
    write_session_file(session_dir / "robinhood.session.json", saved_record(access_token=None))

    # WHEN the second login starts on the same client while the first one's refresh is held
    client, first, second = two_logins(kind, held, {"session_path": session_dir})

    # THEN the first login succeeded, the second raised, and the client is left as the
    # failed second login leaves it: logged out, with no session and no Authorization header
    assert first is None
    assert isinstance(second, OSError)
    assert client._state.get(SessionState).current is None
    assert "Authorization" not in client._state.headers()
    assert call_state(client) == LoginState(logged_in=False, kind=None, session_file=None)


def call_state(client: GuardedClient | AsyncGuardedClient) -> LoginState:
    """The client's ``get_login_state()``, awaited on an ``AsyncClient``."""
    if isinstance(client, AsyncGuardedClient):
        return asyncio.run(client.get_login_state())
    return client.get_login_state()
