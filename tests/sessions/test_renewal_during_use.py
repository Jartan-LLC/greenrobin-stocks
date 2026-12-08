"""Renewal during use: before a request by ``expires_in``, and once on a 401, on both clients.

Each case logs the guarded client in through a ``_sessions`` login (a stored-session login
from a file the test writes, or ``login_with_tokens``), which installs the session hook, then
drives the run's fake clock and the suite mock. The mock's records are cleared after the
login, so ``http.calls`` holds only what the call under test sent. Every token is synthetic
(``support``, ``renewal_support``).
"""

import asyncio
import inspect
import typing
from pathlib import Path
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
import greenrobin_stocks._sessions as sessions_slot
from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    LoginRequiredError,
    RequestRefusedError,
)
from greenrobin_stocks._request import request
from greenrobin_stocks._sessions import SessionConstructArgs, renewal, store
from greenrobin_stocks._sessions.renewal import RENEW_MARGIN_SECONDS
from greenrobin_stocks._sessions.state import Session, SessionState
from tests.conftest import HttpMock, sent
from tests.harness import FakeClock, HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
    refresh_posts,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    token_answer,
)

pytestmark = pytest.mark.unit

# The stored token's lifetime, in seconds; it is issued at the run's clock time.
LIFETIME = 3600
SAMPLE_GET = ("GET", SAMPLE_URL)
TOKEN_POST = ("POST", TOKEN_URL)
OLD_AUTHORIZATION = f"Bearer {PLANTED_ACCESS_TOKEN}"
NEW_AUTHORIZATION = f"Bearer {NEW_ACCESS_TOKEN}"


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def authorizations(http: HttpMock, url: str = SAMPLE_URL) -> list[str | None]:
    return [
        call.request.headers.get("Authorization")
        for call in http.calls
        if str(call.request.url) == url
    ]


def log_in_from_file(
    client: GuardedClient, http: HttpMock, session_file: Path, *, issued_at: float
) -> None:
    """A stored-session login of a token issued at ``issued_at`` for ``LIFETIME``; records cleared."""
    support.write_session_file(
        session_file, support.saved_record(issued_at=issued_at, expires_in=LIFETIME)
    )
    support.accept_check(http)
    client.login()
    assert client.get_login_state().kind is LoginKind.STORED_SESSION
    http.reset()


# Past T + E, or within the margin of it, one refresh then the call


@pytest.mark.parametrize(
    "elapsed",
    [LIFETIME + 1, LIFETIME - 30, LIFETIME - RENEW_MARGIN_SECONDS],
    ids=["past-expiry", "inside-margin", "at-margin"],
)
def test_a_call_past_or_near_expiry_refreshes_once_then_sends_with_the_new_token(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    elapsed: int,
) -> None:
    # GIVEN a session issued at T with lifetime E, and the clock at T + elapsed
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(elapsed)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    # WHEN a guarded call is made
    result = logged_out_client.fetch_sample()

    # THEN one refresh of the stored pair, then the call with the new token: two requests
    assert result == {"ok": True}
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert sent(http.calls[0])[2]["refresh_token"] == PLANTED_REFRESH_TOKEN
    assert authorizations(http) == [NEW_AUTHORIZATION]


# Before the margin, no refresh


def test_a_call_before_the_margin_sends_no_refresh(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(LIFETIME - RENEW_MARGIN_SECONDS - 1)
    http.get(SAMPLE_URL, json={"ok": True})

    assert logged_out_client.fetch_sample() == {"ok": True}

    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]


# An access token with no expires_in never renews before a request


def _log_in_from_four_key_file(client: GuardedClient, http: HttpMock, session_file: Path) -> None:
    support.write_legacy_session_file(session_file)
    support.accept_check(http)
    client.login()


def _log_in_with_an_access_token(client: GuardedClient, http: HttpMock, session_file: Path) -> None:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )


@pytest.mark.parametrize(
    "log_in",
    [_log_in_from_four_key_file, _log_in_with_an_access_token],
    ids=["four-key-file", "access-token-login"],
)
def test_a_session_without_expires_in_sends_no_refresh_at_any_clock_time(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    log_in: Any,
) -> None:
    log_in(logged_out_client, http, session_file)
    http.reset()
    http.get(SAMPLE_URL, json={"ok": True})

    for _ in range(3):
        harness_run.clock.sleep(10 * 365 * 86400)
        assert logged_out_client.fetch_sample() == {"ok": True}

    assert requests_sent(http) == [SAMPLE_GET] * 3
    assert authorizations(http) == [OLD_AUTHORIZATION] * 3


# A refresh-only token login refreshes before its first call


def test_a_refresh_only_token_login_refreshes_before_its_first_call(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    logged_out_client.login_with_tokens(
        refresh_token=PLANTED_REFRESH_TOKEN, device_token=PLANTED_DEVICE_TOKEN
    )
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    assert logged_out_client.fetch_sample() == {"ok": True}

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# Within the new token's lifetime, no second refresh


def test_a_second_call_within_the_renewed_lifetime_sends_no_refresh(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(LIFETIME + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    logged_out_client.fetch_sample()

    # The renewed token's lifetime is the refresh answer's, far longer than LIFETIME.
    harness_run.clock.sleep(LIFETIME * 2)
    logged_out_client.fetch_sample()

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION, NEW_AUTHORIZATION]


# A refresh answer whose lifetime is too large for a float records none


def test_a_refresh_answer_whose_lifetime_is_too_large_for_a_float_records_no_lifetime(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a session past its lifetime, renewed by a refresh whose answer's expires_in is too
    # large for a float
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(LIFETIME + 1)
    http.post(TOKEN_URL, json={**refresh_answer(), "expires_in": 10**400})
    http.get(SAMPLE_URL, json={"ok": True})
    logged_out_client.fetch_sample()

    # WHEN a later call is made
    harness_run.clock.sleep(LIFETIME * 2)
    result = logged_out_client.fetch_sample()

    # THEN it is sent with the renewed token and no refresh: the session records no lifetime
    assert result == {"ok": True}
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION, NEW_AUTHORIZATION]
    # AND the file saved holds no lifetime, so a later login can read it
    saved = store.decode(session_file.read_bytes())
    assert saved is not None
    assert (saved.access_token, saved.expires_in) == (NEW_ACCESS_TOKEN, None)


# A 401 gives one refresh and one resend with the new token, GET and POST


def _post_sample(client: GuardedClient) -> Any:
    return support.run_on(
        client, lambda state: request(state, "POST", SAMPLE_URL, json={"n": 1}, hooked=True)
    )


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_401_gives_one_refresh_then_one_resend_with_the_new_token(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    method: str,
) -> None:
    # GIVEN a session not expired by the clock, and a call answered 401 then 200
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    http.add(method, SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.post(TOKEN_URL, json=refresh_answer())
    http.add(method, SAMPLE_URL, json={"answer": "second"})

    # WHEN the call is made
    if method == "GET":
        result = logged_out_client.fetch_sample()
    else:
        result = _post_sample(logged_out_client)

    # THEN one refresh between the two sends; the resend carries the new token
    assert result == {"answer": "second"}
    assert requests_sent(http) == [(method, SAMPLE_URL), TOKEN_POST, (method, SAMPLE_URL)]
    assert authorizations(http) == [OLD_AUTHORIZATION, NEW_AUTHORIZATION]
    assert len(refresh_posts(http.calls)) == 1


# A second 401 raises the refusal after one refresh and two sends


def test_a_second_401_raises_the_refusal_after_one_refresh_and_two_sends(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(logged_out_client, http, session_file, issued_at=harness_run.clock.now())
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: refused again"})

    with pytest.raises(RequestRefusedError) as excinfo:
        logged_out_client.fetch_sample()

    assert excinfo.value.status == 401
    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST, SAMPLE_GET]
    assert len(refresh_posts(http.calls)) == 1


# A 401 to a request that carried an older token than the current one only resends


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_a_401_to_an_older_token_than_the_current_one_resends_with_no_refresh(
    http: HttpMock, session_dir: Path, kind: str
) -> None:
    # GIVEN a client whose session moves on to a new pair while its first request is in flight
    states: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == SAMPLE_URL and len(authorizations(http)) == 0:
            state = states[0]
            sessions = state.get(SessionState)
            current = sessions.current
            renewed = renewal_support.pair_record(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN)
            state.set_header("Authorization", NEW_AUTHORIZATION)
            sessions._set_current(Session(renewed, current.kind, current.session_file))
        return http.handle(request)

    sync_cls, async_cls = renewal_support.bound_clients(session_path=session_dir)
    client = build_client(
        sync_cls if kind == "Client" else async_cls, handler=handler, logged_in=False
    )
    states.append(client._state)
    support.call(
        client,
        "login_with_tokens",
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.get(SAMPLE_URL, json={"ok": True})

    # WHEN the call is made and answered 401 for the old token
    assert support.call(client, "fetch_sample") == {"ok": True}

    # THEN no refresh: the resend carries the newer token the session already holds
    assert refresh_posts(http.calls) == []
    assert requests_sent(http) == [SAMPLE_GET, SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION, NEW_AUTHORIZATION]


# On AsyncClient, other tasks run while a renewal waits on the token endpoint


def test_other_tasks_run_while_an_async_renewal_waits_on_the_token_endpoint(
    session_dir: Path,
) -> None:
    order: list[str] = []

    async def scenario() -> Any:
        waiting, released = asyncio.Event(), asyncio.Event()

        async def handler(request: httpx2.Request) -> httpx2.Response:
            if str(request.url) == TOKEN_URL:
                order.append("refresh waiting")
                waiting.set()
                await released.wait()
                order.append("refresh answered")
                return httpx2.Response(200, json=refresh_answer())
            order.append("sample")
            return httpx2.Response(200, json={"ok": True})

        async def other_task() -> None:
            # Runs only once the refresh is in flight, then lets it finish.
            await waiting.wait()
            order.append("other task ran")
            released.set()

        client = renewal_support.async_guarded_client(handler, session_path=session_dir)
        try:
            await client.login_with_tokens(
                refresh_token=PLANTED_REFRESH_TOKEN, device_token=PLANTED_DEVICE_TOKEN
            )
            result, _ = await asyncio.wait_for(
                asyncio.gather(client.fetch_sample(), other_task()), timeout=5
            )
        finally:
            await typing.cast("httpx2.AsyncClient", client._state.http).aclose()
        return result

    assert asyncio.run(scenario()) == {"ok": True}
    assert order == ["refresh waiting", "other task ran", "refresh answered", "sample"]


# A client not logged in raises the guard's exception and sends no refresh


def test_a_client_not_logged_in_raises_the_guard_and_sends_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    with pytest.raises(LoginRequiredError):
        logged_out_client.fetch_sample()

    assert http.calls == []


# Of two clients with their own sessions, only the expired one refreshes


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
@pytest.mark.parametrize("storing", ["separate-files", "storing-off"])
def test_only_the_client_whose_token_expired_sends_a_refresh(
    tmp_path: Path, kind: str, storing: str
) -> None:
    def make(name: str) -> tuple[GuardedClient, HttpMock, FakeClock]:
        settings: dict[str, Any] = (
            {"session_path": tmp_path / name}
            if storing == "separate-files"
            else {"store_session": False}
        )
        mock, clock = HttpMock(), FakeClock()
        sync_cls, async_cls = renewal_support.bound_clients(**settings)
        built = build_client(
            sync_cls if kind == "Client" else async_cls,
            handler=mock.handle,
            logged_in=False,
            clock=clock,
        )
        mock.post(TOKEN_URL, json=token_answer(expires_in=LIFETIME))
        support.call(built, "login", USERNAME, PLANTED_PASSWORD)
        mock.reset()
        mock.post(TOKEN_URL, json=refresh_answer())
        mock.get(SAMPLE_URL, json={"ok": True})
        return typing.cast("GuardedClient", built), mock, clock

    expired, expired_http, expired_clock = make("expired")
    fresh, fresh_http, _ = make("fresh")
    expired_clock.sleep(LIFETIME + 1)

    support.call(expired, "fetch_sample")
    support.call(fresh, "fetch_sample")

    assert requests_sent(expired_http) == [TOKEN_POST, SAMPLE_GET]
    assert requests_sent(fresh_http) == [SAMPLE_GET]


# Renewal adds no public name, method or parameter


SLOT_METHODS = {"login", "login_with_tokens", "logout", "get_login_state", "refresh_token"}
SESSION_SETTINGS = {
    "session_path",
    "session_name",
    "store_session",
    "expires_in",
    "scope",
    "keep_alive_age",
}


def test_renewal_defines_no_class_and_the_slot_s_public_methods_are_its_frozen_ones() -> None:
    assert [
        name
        for name, value in vars(renewal).items()
        if inspect.isclass(value) and value.__module__ == renewal.__name__
    ] == []
    for mixin in (sessions_slot.SyncMethods, sessions_slot.AsyncMethods):
        public = {name for name in vars(mixin) if not name.startswith("_")}
        assert public <= SLOT_METHODS


def test_the_slot_s_constructor_settings_are_its_six_on_both_clients() -> None:
    assert set(typing.get_type_hints(SessionConstructArgs)) <= SESSION_SETTINGS
    for cls in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        parameters = set(inspect.signature(cls).parameters)
        assert parameters >= SESSION_SETTINGS
        assert not {name for name in parameters if "renew" in name or "margin" in name}
