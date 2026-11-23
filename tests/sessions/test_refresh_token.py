"""``refresh_token()`` on one client at a time, on both clients.

Each case logs the guarded client in from a session file the test writes (the stored
session's check is accepted) or from tokens, both of which install the session hook, then
clears the mock's records, so ``http.calls`` holds only what ``refresh_token()`` and the
calls after it sent. No case may send a login, verification or approval request or ask
anything on the terminal. Every token is synthetic (``support``, ``renewal_support``).
"""

import inspect
import typing
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    FullLoginRequiredError,
    LoginKind,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RetryLaterError,
)
from greenrobin_stocks._sessions import store, wire
from greenrobin_stocks._sessions.errors import FULL_LOGIN_MESSAGE
from greenrobin_stocks._sessions.renewal import KEEP_ALIVE_RETRY_SECONDS
from greenrobin_stocks._sessions.state import Session, SessionRecord, SessionState
from tests.conftest import HttpMock, sent
from tests.convention import assert_follows_convention
from tests.harness import HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    ANSWER_EXPIRES_IN,
    ANSWER_SCOPE,
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    NOT_CONNECTED,
    NOT_CONNECTED_IDS,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
)
from tests.sessions.support import (
    CHECK_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    SAVED_SCOPE,
    TOKEN_URL,
)

pytestmark = pytest.mark.unit

LIFETIME = 3600
# A clock move that leaves the token inside renewal's margin, short of its expiry.
INSIDE_MARGIN = LIFETIME - 30
TOKEN_POST = ("POST", TOKEN_URL)
SAMPLE_GET = ("GET", SAMPLE_URL)
CHECK = ("GET", f"{CHECK_URL}?nonzero=true")


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def settings(session_dir: Path) -> dict[str, Any]:
    """The constructor settings; a case parametrizes it to turn storing off."""
    return {"session_path": session_dir}


@pytest.fixture
def harness_clients(settings: dict[str, Any]) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(**settings)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing here may ask on the terminal: a prompt fails the case.
    support.refuse_prompts(monkeypatch)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def log_in_from_file(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    *,
    expires_in: int | None = LIFETIME,
) -> bytes:
    """Log in from a stored session issued now; clear the mock; return the file's bytes."""
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=expires_in),
    )
    support.accept_check(http)
    client.login()
    http.reset()
    return session_file.read_bytes()


def log_in_from_tokens(client: GuardedClient, **tokens: str | None) -> None:
    """Log in from the planted tokens, ``tokens`` replacing any; clears nothing (sends nothing)."""
    given: dict[str, str | None] = {
        "access_token": PLANTED_ACCESS_TOKEN,
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
        **tokens,
    }
    client.login_with_tokens(
        access_token=given["access_token"],
        refresh_token=given["refresh_token"],
        device_token=given["device_token"],
    )


def saved(session_file: Path) -> SessionRecord:
    record = store.decode(session_file.read_bytes())
    assert record is not None
    return record


def session(harness_run: HarnessRun) -> Session:
    current = harness_run.client._state.get(SessionState).current
    assert current is not None
    return current


def assert_sample_carries(client: GuardedClient, http: HttpMock, access_token: str) -> None:
    """The next guarded call carries ``access_token`` and sends nothing else first."""
    sent_before = len(http.calls)
    http.get(SAMPLE_URL, json={"ok": True})
    assert client.fetch_sample() == {"ok": True}
    assert requests_sent(http)[sent_before:] == [SAMPLE_GET]
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {access_token}"


def assert_only_refresh_grants(http: HttpMock) -> None:
    """No login, verification or approval request: every request is a refresh grant."""
    for call in http.calls:
        method, url, body = sent(call)
        assert (method, url) == TOKEN_POST
        assert body["grant_type"] == "refresh_token"


# One refresh, None returned, the new pair saved and used


def test_refresh_token_sends_one_refresh_returns_none_and_saves_the_new_pair(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a client logged in from a stored session whose token the clock hasn't expired
    log_in_from_file(harness_run, client, http, session_file)
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the caller refreshes
    result = client.refresh_token()

    # THEN one request, the refresh with renewal's body, and None returned
    assert result is None
    assert requests_sent(http) == [TOKEN_POST]
    assert sent(http.calls[0])[2] == {
        "grant_type": "refresh_token",
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
        "client_id": wire.CLIENT_ID,
        "scope": SAVED_SCOPE,
        "expires_in": LIFETIME,
    }
    # The file holds the new pair, issued on the client's clock, with the answer's lifetime.
    assert saved(session_file) == SessionRecord(
        token_type="Bearer",  # noqa: S106 -- a token type, not a secret
        access_token=NEW_ACCESS_TOKEN,
        refresh_token=NEW_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
        issued_at=harness_run.clock.now(),
        expires_in=ANSWER_EXPIRES_IN,
        scope=ANSWER_SCOPE,
        username=None,
    )
    # The next guarded call carries the new token and sends no refresh.
    assert_sample_carries(client, http, NEW_ACCESS_TOKEN)


def test_another_client_logs_in_from_the_refreshed_pair_with_no_token_request(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    settings: dict[str, Any],
) -> None:
    log_in_from_file(harness_run, client, http, session_file)
    http.post(TOKEN_URL, json=refresh_answer())
    client.refresh_token()

    other_http = HttpMock()
    support.accept_check(other_http)
    sync_cls, async_cls = renewal_support.bound_clients(**settings)
    other = build_client(
        sync_cls if harness_run.kind == "Client" else async_cls,
        handler=other_http.handle,
        logged_in=False,
    )
    support.call(other, "login")
    state = support.call(other, "get_login_state")

    assert requests_sent(other_http) == [CHECK]
    assert other_http.calls[0].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"
    assert state.kind is LoginKind.STORED_SESSION


def test_after_a_login_that_refreshed_refresh_token_sends_its_own_refresh(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a stored session whose access token Robinhood refuses, so login() refreshes it
    support.write_session_file(
        session_file, support.saved_record(issued_at=harness_run.clock.now(), expires_in=LIFETIME)
    )
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the scheduled-job recipe runs: login(), then refresh_token()
    client.login()
    client.refresh_token()

    # THEN after the refused check, two refreshes: login()'s from the stored pair, then
    # refresh_token()'s from the pair login() was given
    assert requests_sent(http) == [CHECK, TOKEN_POST, TOKEN_POST]
    assert sent(http.calls[1])[2]["refresh_token"] == PLANTED_REFRESH_TOKEN
    assert sent(http.calls[2])[2]["refresh_token"] == NEW_REFRESH_TOKEN


# A stale session, three ways: expired, inside the margin, no expires_in


@pytest.mark.parametrize(
    "staleness",
    [(LIFETIME, LIFETIME + 1), (LIFETIME, INSIDE_MARGIN), (None, 0)],
    ids=["expired-by-the-clock", "inside-the-margin", "no-expires-in"],
)
def test_a_stale_session_or_one_of_no_lifetime_is_refreshed_once_and_renewed_no_more(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    staleness: tuple[int | None, int],
) -> None:
    # GIVEN a stored session the clock has expired, brought inside the margin, or of no lifetime
    expires_in, advance = staleness
    log_in_from_file(harness_run, client, http, session_file, expires_in=expires_in)
    harness_run.clock.sleep(advance)
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the caller refreshes, then makes a guarded call
    assert client.refresh_token() is None
    assert_sample_carries(client, http, NEW_ACCESS_TOKEN)

    # THEN exactly one refresh at the token URL, and no other renewal before or after it
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]


# Storing off, the new pair is used and no file is written


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_with_storing_off_refresh_token_uses_the_new_pair_and_writes_no_file(
    client: GuardedClient, http: HttpMock, tmp_path: Path
) -> None:
    log_in_from_tokens(client)
    http.post(TOKEN_URL, json=refresh_answer())

    assert client.refresh_token() is None

    assert requests_sent(http) == [TOKEN_POST]
    assert_sample_carries(client, http, NEW_ACCESS_TOKEN)
    assert list(tmp_path.rglob("*")) == []


# A refresh refused, lost or without a new pair


@pytest.mark.parametrize("status", [400, 401])
def test_a_refused_refresh_raises_full_login_with_its_cause_and_leaves_the_file(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a stored session, and a refresh Robinhood refuses
    content = log_in_from_file(harness_run, client, http, session_file)
    body = {"error": "invalid_grant"}
    http.post(TOKEN_URL, status=status, json=body)

    # WHEN the caller refreshes
    with pytest.raises(FullLoginRequiredError) as excinfo:
        client.refresh_token()

    # THEN the fixed message, the refusal as cause with its status and body, one refresh,
    # no login request, and the file unchanged
    assert str(excinfo.value) == FULL_LOGIN_MESSAGE
    cause = excinfo.value.__cause__
    assert isinstance(cause, RequestRefusedError)
    assert (cause.status, cause.body) == (status, body)
    assert requests_sent(http) == [TOKEN_POST]
    assert_only_refresh_grants(http)
    assert session_file.read_bytes() == content


@pytest.mark.parametrize(
    "error",
    [
        httpx2.ReadTimeout("synthetic"),
        httpx2.RemoteProtocolError("synthetic: disconnected without an answer"),
    ],
    ids=["timeout", "broken-connection"],
)
def test_a_lost_refresh_raises_full_login_is_not_resent_and_leaves_the_file(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    error: Exception,
) -> None:
    content = log_in_from_file(harness_run, client, http, session_file)
    http.post(TOKEN_URL, body=error)

    with pytest.raises(FullLoginRequiredError) as excinfo:
        client.refresh_token()

    assert isinstance(excinfo.value.__cause__, RequestFailedError)
    assert requests_sent(http) == [TOKEN_POST]
    assert session_file.read_bytes() == content


@pytest.mark.parametrize(("error", "raised"), NOT_CONNECTED, ids=NOT_CONNECTED_IDS)
def test_a_refresh_that_never_connected_raises_and_leaves_the_session_usable(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    error: Exception,
    raised: type[Exception],
) -> None:
    content = log_in_from_file(harness_run, client, http, session_file)
    before = session(harness_run)
    http.post(TOKEN_URL, body=error)

    with pytest.raises(raised):
        client.refresh_token()

    assert requests_sent(http) == [TOKEN_POST]
    assert session(harness_run) == before
    assert session_file.read_bytes() == content
    # A second call refreshes the same pair.
    http.post(TOKEN_URL, json=refresh_answer())
    client.refresh_token()
    assert sent(http.calls[1])[2]["refresh_token"] == PLANTED_REFRESH_TOKEN
    assert saved(session_file).access_token == NEW_ACCESS_TOKEN


@pytest.mark.parametrize(
    "answer",
    [
        {"refresh_token": NEW_REFRESH_TOKEN, "token_type": "Bearer"},
        {"access_token": NEW_ACCESS_TOKEN, "token_type": "Bearer"},
    ],
    ids=["no-access-token", "no-refresh-token"],
)
def test_an_answer_without_a_new_pair_raises_full_login_and_saves_nothing(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    answer: dict[str, str],
) -> None:
    content = log_in_from_file(harness_run, client, http, session_file)
    http.post(TOKEN_URL, json=answer)

    with pytest.raises(FullLoginRequiredError):
        client.refresh_token()

    assert requests_sent(http) == [TOKEN_POST]
    assert session_file.read_bytes() == content
    assert session(harness_run).record.access_token == PLANTED_ACCESS_TOKEN


# No refresh token, or no device token: nothing sent


@pytest.mark.parametrize(
    "missing",
    [{"refresh_token": None}, {"device_token": None}],
    ids=["no-refresh-token", "no-device-token"],
)
def test_a_session_it_can_t_refresh_raises_full_login_with_nothing_sent(
    client: GuardedClient, http: HttpMock, missing: dict[str, None]
) -> None:
    log_in_from_tokens(client, **missing)

    with pytest.raises(FullLoginRequiredError) as excinfo:
        client.refresh_token()

    assert str(excinfo.value) == FULL_LOGIN_MESSAGE
    assert http.calls == []


# 429 and 503 raise retry-later, the session kept; a later call renews


@pytest.mark.parametrize("status", [429, 503])
def test_a_refresh_answered_retry_later_keeps_the_session_and_a_later_call_renews(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a stored session, and a refresh answered "retry later"
    content = log_in_from_file(harness_run, client, http, session_file)
    before = session(harness_run)
    http.post(TOKEN_URL, status=status, json={"detail": "synthetic: later"})

    # WHEN the caller refreshes
    with pytest.raises(RetryLaterError) as excinfo:
        client.refresh_token()

    # THEN retry-later with Robinhood's status, one request, the session and file unchanged
    assert excinfo.value.status == status
    assert requests_sent(http) == [TOKEN_POST]
    assert session(harness_run) == before
    assert session_file.read_bytes() == content

    # WHEN Robinhood accepts a refresh made once the wait is over
    harness_run.clock.sleep(KEEP_ALIVE_RETRY_SECONDS)
    http.post(TOKEN_URL, json=refresh_answer())
    assert client.refresh_token() is None

    # THEN it renewed: the new pair saved and used
    assert requests_sent(http) == [TOKEN_POST, TOKEN_POST]
    assert saved(session_file).access_token == NEW_ACCESS_TOKEN
    assert_sample_carries(client, http, NEW_ACCESS_TOKEN)


# After the exception, the call raises again and sends nothing


def test_after_full_login_is_raised_refresh_token_raises_again_with_nothing_sent(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    content = log_in_from_file(harness_run, client, http, session_file)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    with pytest.raises(FullLoginRequiredError):
        client.refresh_token()
    http.reset()

    with pytest.raises(FullLoginRequiredError) as excinfo:
        client.refresh_token()

    assert str(excinfo.value) == FULL_LOGIN_MESSAGE
    assert http.calls == []
    assert session_file.read_bytes() == content


# The guard, and a logged-in client with no session


def test_a_client_not_logged_in_raises_the_guard_s_exception_with_nothing_sent(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    with pytest.raises(LoginRequiredError, match="refresh_token"):
        logged_out_client.refresh_token()

    assert http.calls == []


def test_a_client_marked_logged_in_with_no_session_raises_full_login_with_nothing_sent(
    client: GuardedClient, http: HttpMock
) -> None:
    with pytest.raises(FullLoginRequiredError) as excinfo:
        client.refresh_token()

    assert str(excinfo.value) == FULL_LOGIN_MESSAGE
    assert http.calls == []


# The public surface


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_refresh_token_takes_no_argument_declares_none_and_follows_the_convention(
    cls: type[Client] | type[AsyncClient],
) -> None:
    method = cls.refresh_token

    assert list(inspect.signature(method).parameters) == ["self"]
    assert typing.get_type_hints(method) == {"return": type(None)}
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert_follows_convention(method)


def test_the_interim_module_level_refresh_token_keeps_its_signature() -> None:
    from greenrobin_stocks import authentication  # noqa: PLC0415 -- the interim module, read once

    assert list(inspect.signature(authentication.refresh_token).parameters) == ["refresh_token"]
