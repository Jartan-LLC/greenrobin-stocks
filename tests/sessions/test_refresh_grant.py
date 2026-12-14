"""``login`` refreshes a refused stored session before a full login, on both clients.

Each case runs ``login`` through the harness on a client that has not logged in, with the
session file in a temporary directory and the constructor's ``scope`` and ``expires_in`` set
to values neither the file nor Robinhood's answers hold, so a refresh body shows which one it
sent. The refresh grant goes to the token endpoint the full login uses; the mock answers both
in registration order. Every token is synthetic (``support``, ``renewal_support``).
"""

import json
import stat
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    LoginState,
    RetryLaterError,
)
from greenrobin_stocks._sessions import store, wire
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import SessionRecord, SessionState, Trigger
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    ANSWER_EXPIRES_IN,
    ANSWER_SCOPE,
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    NOT_CONNECTED,
    NOT_CONNECTED_IDS,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
    refresh_posts,
)
from tests.sessions.support import (
    CHECK_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    token_answer,
)

pytestmark = pytest.mark.unit

CLIENT_EXPIRES_IN = 7200
CLIENT_SCOPE = "client-scope"
FULL_ACCESS_TOKEN = "acc-Fl2Wm9"  # noqa: S105 -- synthetic
FULL_REFRESH_TOKEN = "ref-Fl6Tb3"  # noqa: S105 -- synthetic
LOGGED_OUT = LoginState(logged_in=False, kind=None, session_file=None)
CHECK = ("GET", f"{CHECK_URL}?nonzero=true")
TOKEN_POST = ("POST", TOKEN_URL)


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def settings(session_dir: Path) -> dict[str, Any]:
    """The constructor settings; a case parametrizes ``extra`` to add to them."""
    return {"session_path": session_dir, "expires_in": CLIENT_EXPIRES_IN, "scope": CLIENT_SCOPE}


@pytest.fixture
def harness_clients(settings: dict[str, Any]) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(**settings)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing here asks: stored logins need no answer, full logins are given both.
    support.refuse_prompts(monkeypatch)


def write_full_login_file(session_file: Path) -> None:
    support.write_session_file(session_file, support.saved_record())


def write_legacy_file(session_file: Path) -> None:
    support.write_legacy_session_file(session_file)


FILE_FORMATS = pytest.mark.parametrize(
    "write_file",
    [write_full_login_file, write_legacy_file],
    ids=["full-login-file", "four-key-file"],
)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def saved(session_file: Path) -> SessionRecord:
    record = store.decode(session_file.read_bytes())
    assert record is not None
    return record


def expected_refresh_body() -> dict[str, Any]:
    return {
        "grant_type": "refresh_token",
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
        "client_id": wire.CLIENT_ID,
        "scope": CLIENT_SCOPE,
        "expires_in": CLIENT_EXPIRES_IN,
    }


def assert_sample_carries(client: GuardedClient, http: HttpMock, access_token: str) -> None:
    http.get(SAMPLE_URL, json={"ok": True})
    assert client.fetch_sample() == {"ok": True}
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {access_token}"


# One refresh with the stored tokens and the client's settings; a stored-session login


@FILE_FORMATS
def test_a_refused_stored_session_is_refreshed_once_and_logged_in_from_it(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    write_file: Callable[[Path], None],
) -> None:
    # GIVEN a stored session whose check is refused, and a refresh Robinhood accepts
    write_file(session_file)
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the caller logs in with nothing to answer prompts
    logged_out_client.login()

    # THEN the check, then one refresh with the stored tokens and the client's settings
    assert requests_sent(http) == [CHECK, TOKEN_POST]
    assert sent(http.calls[1])[2] == expected_refresh_body()
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.STORED_SESSION, session_file=session_file
    )
    assert_sample_carries(logged_out_client, http, NEW_ACCESS_TOKEN)
    # The file records what times the next renewal: the run's clock and the answer's lifetime.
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


def test_the_refresh_after_robinhood_refused_the_stored_token_carries_no_authorization(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a stored session whose check is refused, and a refresh Robinhood accepts
    write_full_login_file(session_file)
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the caller logs in
    logged_out_client.login()

    # THEN the check carried the stored token, and the refresh carries no Authorization
    assert requests_sent(http) == [CHECK, TOKEN_POST]
    check, refresh = (call.request for call in http.calls)
    assert check.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert "Authorization" not in refresh.headers


def test_a_four_key_file_s_first_refresh_writes_all_seven_keys(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_legacy_session_file(session_file)
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    logged_out_client.login()

    assert sorted(json.loads(session_file.read_bytes())) == sorted(
        [
            "token_type",
            "access_token",
            "refresh_token",
            "device_token",
            "issued_at",
            "expires_in",
            "scope",
        ]
    )


def test_a_refresh_only_file_with_a_device_token_is_refreshed_at_login_with_no_check(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record(access_token=None))
    http.post(TOKEN_URL, json=refresh_answer())

    logged_out_client.login()

    assert requests_sent(http) == [TOKEN_POST]
    assert sent(http.calls[0])[2] == expected_refresh_body()
    assert "Authorization" not in http.calls[0].request.headers
    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    assert_sample_carries(logged_out_client, http, NEW_ACCESS_TOKEN)


# The saved file, its mode, and another client using the new pair


@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes: Windows has no 0600 to check"
)
def test_the_renewed_file_is_0600(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    write_full_login_file(session_file)
    session_file.chmod(0o644)
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    logged_out_client.login()

    assert stat.S_IMODE(session_file.stat().st_mode) == 0o600


def test_another_client_logs_in_from_the_renewed_pair_with_no_refresh(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    settings: dict[str, Any],
) -> None:
    write_full_login_file(session_file)
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())
    logged_out_client.login()

    other_http = HttpMock()
    support.accept_check(other_http)
    sync_cls, async_cls = renewal_support.bound_clients(**settings)
    other = build_client(
        sync_cls if harness_run.kind == "Client" else async_cls,
        handler=other_http.handle,
        logged_in=False,
    )
    support.call(other, "login")

    assert requests_sent(other_http) == [CHECK]
    assert other_http.calls[0].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"
    assert support.call(other, "get_login_state").kind is LoginKind.STORED_SESSION


# Storing off, a renewal uses the new pair and writes no file


@pytest.mark.parametrize(
    "settings",
    [{"store_session": False, "expires_in": CLIENT_EXPIRES_IN, "scope": CLIENT_SCOPE}],
)
def test_with_storing_off_a_renewal_uses_the_new_pair_and_writes_no_file(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, tmp_path: Path
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    sessions = harness_run.client._state.get(SessionState)
    current = sessions.current
    assert current is not None
    http.post(TOKEN_URL, json=refresh_answer())

    support.run_on(
        logged_out_client, lambda state: renew(state, current.record, Trigger.REFRESH_TOKEN)
    )

    assert sent(http.calls[0])[2] == expected_refresh_body()
    assert_sample_carries(logged_out_client, http, NEW_ACCESS_TOKEN)
    assert list(tmp_path.rglob("*")) == []
    renewed = sessions.current
    assert renewed is not None
    assert renewed.session_file is None


# A refresh refused, lost or malformed goes to a full login


REFRESH_FAILURES = pytest.mark.parametrize(
    "reply",
    [
        {"status": 400, "json": {"error": "invalid_grant"}},
        {"status": 401, "json": {"detail": "synthetic: refused"}},
        {"body": httpx2.ReadTimeout("synthetic")},
        {"body": httpx2.RemoteProtocolError("synthetic: disconnected without an answer")},
        {"json": {"refresh_token": NEW_REFRESH_TOKEN, "token_type": "Bearer"}},
        {"json": {"access_token": NEW_ACCESS_TOKEN, "token_type": "Bearer"}},
        {"json": [NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN]},
    ],
    ids=["400", "401", "timeout", "broken-connection", "no-access", "no-refresh", "not-an-object"],
)


@REFRESH_FAILURES
def test_a_failed_refresh_goes_to_one_full_login_with_the_stored_device_token(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, reply: dict[str, Any]
) -> None:
    # GIVEN a refused check, a refresh that fails as ``reply`` says, then a full login's answer
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    support.refuse_check(http)
    http.post(TOKEN_URL, **reply)
    http.post(
        TOKEN_URL,
        json=token_answer(access_token=FULL_ACCESS_TOKEN, refresh_token=FULL_REFRESH_TOKEN),
    )

    # WHEN the caller logs in
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN exactly one refresh, not resent, then the full login with the stored device token
    assert requests_sent(http) == [CHECK, TOKEN_POST, TOKEN_POST]
    assert len(refresh_posts(http.calls)) == 1
    login_body = sent(http.calls[2])[2]
    assert (login_body["grant_type"], login_body["device_token"]) == (
        "password",
        PLANTED_DEVICE_TOKEN,
    )
    assert "Authorization" not in http.calls[2].request.headers
    # Nothing from the refresh was saved: the full login's write replaced the file.
    record = saved(session_file)
    assert (record.access_token, record.refresh_token, record.device_token) == (
        FULL_ACCESS_TOKEN,
        FULL_REFRESH_TOKEN,
        PLANTED_DEVICE_TOKEN,
    )
    assert logged_out_client.get_login_state().kind is LoginKind.FULL


# No device token, no refresh


@pytest.mark.parametrize(
    "record",
    [
        support.saved_record(access_token=None),
        support.saved_record(),
    ],
    ids=["refresh-only-file", "checked-file"],
)
def test_a_stored_session_without_a_device_token_goes_to_a_full_login_with_no_refresh(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, record: SessionRecord
) -> None:
    support.write_session_file(session_file, replace(record, device_token=None, username=USERNAME))
    support.refuse_check(http)
    http.post(TOKEN_URL, json=token_answer(access_token=FULL_ACCESS_TOKEN))

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert refresh_posts(http.calls) == []
    login_body = sent(http.calls[-1])[2]
    assert login_body["grant_type"] == "password"
    assert saved(session_file).access_token == FULL_ACCESS_TOKEN
    assert logged_out_client.get_login_state().kind is LoginKind.FULL


# 429 and 503 raise retry-later; no full login, the file unchanged


@pytest.mark.parametrize("status", [429, 503])
def test_a_refresh_answered_retry_later_raises_it_with_the_file_unchanged(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    content = session_file.read_bytes()
    support.refuse_check(http)
    http.post(TOKEN_URL, status=status, json={"detail": "synthetic: later"})

    with pytest.raises(RetryLaterError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert excinfo.value.status == status
    assert requests_sent(http) == [CHECK, TOKEN_POST]
    assert session_file.read_bytes() == content
    assert logged_out_client.get_login_state() == LOGGED_OUT
    state = harness_run.client._state
    assert "Authorization" not in state.headers()
    assert state.get(SessionState).current is None


# A refresh whose connection is never made raises; no full login, the file unchanged


@pytest.mark.parametrize(("error", "raised"), NOT_CONNECTED, ids=NOT_CONNECTED_IDS)
def test_a_refresh_that_never_connected_raises_with_no_full_login_and_the_file_unchanged(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    error: Exception,
    raised: type[Exception],
) -> None:
    # GIVEN a refused check, then a refresh whose connection is never made
    write_full_login_file(session_file)
    content = session_file.read_bytes()
    support.refuse_check(http)
    http.post(TOKEN_URL, body=error)

    # WHEN a job logs in with no credentials, THEN it raises with no prompt (``_no_prompt``)
    with pytest.raises(raised):
        logged_out_client.login()

    assert requests_sent(http) == [CHECK, TOKEN_POST]
    assert session_file.read_bytes() == content
    assert logged_out_client.get_login_state() == LOGGED_OUT

    # AND a later login refreshes the same stored pair
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())
    logged_out_client.login()
    assert sent(http.calls[-1])[2] == expected_refresh_body()
    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    assert saved(session_file).access_token == NEW_ACCESS_TOKEN


# The file already holds another pair, so login adopts it with no refresh


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_a_file_renewed_meanwhile_is_adopted_with_no_refresh_and_no_full_login(
    http: HttpMock, session_file: Path, settings: dict[str, Any], kind: str
) -> None:
    # GIVEN a stored session whose check is refused after another sharer saved a new pair
    write_full_login_file(session_file)
    other = renewal_support.pair_record(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN)

    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url).startswith(CHECK_URL):
            support.write_session_file(session_file, other)
        return http.handle(request)

    support.refuse_check(http)
    sync_cls, async_cls = renewal_support.bound_clients(**settings)
    client = build_client(
        sync_cls if kind == "Client" else async_cls, handler=handler, logged_in=False
    )

    # WHEN the caller logs in
    support.call(client, "login")

    # THEN the login took the file's pair: the check only, no refresh, no full login
    assert requests_sent(http) == [CHECK]
    assert support.call(client, "get_login_state") == LoginState(
        logged_in=True, kind=LoginKind.STORED_SESSION, session_file=session_file
    )
    http.get(SAMPLE_URL, json={"ok": True})
    support.call(client, "fetch_sample")
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {OTHER_ACCESS_TOKEN}"
