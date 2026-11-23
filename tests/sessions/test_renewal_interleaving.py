"""A logout or a login while a renewal waits for Robinhood wins over that renewal's result.

The renewal is real: a guarded call is answered 401, and its refresh reaches the endpoint,
which holds it until the test has logged the client out, or in from other tokens, on another
thread (``Client``) or task (``AsyncClient``). Then the refresh is answered, accepted or
refused. Every token is synthetic (``support``, ``renewal_support``).
"""

import asyncio
import contextlib
import logging
import threading
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._sessions import store, wire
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
