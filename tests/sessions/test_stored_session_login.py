"""The login from a stored session on both clients: one check, its refusal, its failure.

Each case runs ``login`` through the harness on a client that has not logged in, on the
suite mock, with the session file in a temporary directory: written by the test, with a
full login's keys or the four a token login stores, or by a full login on another client of
the same kind. Every token is synthetic (``support``).
"""

import json
import logging
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    LoginRequiredError,
    LoginState,
    RequestRefusedError,
    RequestTimeoutError,
)
from greenrobin_stocks._request import RequestSettings
from greenrobin_stocks._sessions import codec, store
from greenrobin_stocks._sessions.hook import SessionHookImpl
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun, build_client
from tests.sessions import support
from tests.sessions.support import (
    CHECK_URL,
    GUARDED_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    token_answer,
)

pytestmark = pytest.mark.unit

NEW_ACCESS_TOKEN = "acc-New5r"  # noqa: S105 -- synthetic
LOGGED_OUT = LoginState(logged_in=False, kind=None, session_file=None)
LEGACY_RECORD = SessionRecord(
    token_type="Bearer",  # noqa: S106 -- a token type, not a secret
    access_token=PLANTED_ACCESS_TOKEN,
    refresh_token=PLANTED_REFRESH_TOKEN,
    device_token=PLANTED_DEVICE_TOKEN,
    issued_at=None,
    expires_in=None,
    scope=None,
    username=None,
)


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def settings() -> dict[str, Any]:
    """Constructor settings beside ``session_path``; a case parametrizes it to change them."""
    return {}


@pytest.fixture
def harness_clients(
    session_dir: Path, settings: dict[str, Any]
) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir, **settings)


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    # No login here asks anything: the stored ones need no answer, the full ones get both.
    support.refuse_prompts(monkeypatch)


def full_login_on_another_client(run: HarnessRun, session_dir: Path) -> None:
    """Log a second client of the run's kind in by a full login, storing its session."""
    other_http = HttpMock()
    other_http.post(TOKEN_URL, json=token_answer())
    sync_cls, async_cls = support.clients_with(session_path=session_dir)
    other = build_client(
        sync_cls if run.kind == "Client" else async_cls, handler=other_http.handle, logged_in=False
    )
    support.call(other, "login", USERNAME, PLANTED_PASSWORD)
    assert support.call(other, "get_login_state").kind is LoginKind.FULL


def write_full_login_file(run: HarnessRun, session_file: Path) -> None:
    full_login_on_another_client(run, session_file.parent)


def write_legacy_file(run: HarnessRun, session_file: Path) -> None:
    support.write_legacy_session_file(session_file)


FILE_FORMATS = pytest.mark.parametrize(
    "write_file",
    [write_full_login_file, write_legacy_file],
    ids=["full-login-file", "four-key-file"],
)
WriteFile = Callable[[HarnessRun, Path], None]


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def current_record(run: HarnessRun) -> SessionRecord | None:
    session = run.client._state.get(SessionState).current
    return None if session is None else session.record


# One check, no approval, no prompt


@FILE_FORMATS
def test_a_stored_session_logs_in_with_one_check_and_no_approval_or_prompt(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    write_file: WriteFile,
) -> None:
    # GIVEN a session file and a check Robinhood accepts; any prompt fails the test (_no_prompt)
    write_file(harness_run, session_file)
    support.accept_check(http)

    # WHEN the caller logs in with nothing to answer prompts
    result = logged_out_client.login()

    # THEN one check GET carrying the stored token, and nothing else, was sent
    assert result is None
    assert requests_sent(http) == [("GET", f"{CHECK_URL}?nonzero=true")]
    assert http.calls[0].request.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.STORED_SESSION, session_file=session_file
    )
    # A guarded call carries the stored token, and the login installed the session hook.
    http.get(GUARDED_URL, json={"ok": True})
    assert logged_out_client.get_guarded() == {"ok": True}
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"
    hook = harness_run.client._state.get(RequestSettings).session_hook
    assert isinstance(hook, SessionHookImpl)


# The loaded record is committed unchanged


@pytest.mark.parametrize("settings", [{"expires_in": 3600, "scope": "client-scope"}])
def test_the_stored_login_keeps_the_saved_record_s_age_lifetime_and_scope(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record())
    support.accept_check(http)

    logged_out_client.login()

    assert harness_run.clock.now() != support.SAVED_AT
    assert current_record(harness_run) == support.saved_record()


def test_a_four_key_file_s_record_keeps_its_age_lifetime_and_scope_absent(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_legacy_session_file(session_file)
    support.accept_check(http)

    logged_out_client.login()

    assert current_record(harness_run) == LEGACY_RECORD
    assert json.loads(session_file.read_bytes()) == {
        "token_type": "Bearer",
        "access_token": PLANTED_ACCESS_TOKEN,
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
    }


# A check refused 401 goes to the refused point; with its refresh refused too, to
# the full login with the file's device token (the refresh is test_refresh_grant.py's).
# The login takes its username from the prompt: given one, it would refuse the four-key file.


@FILE_FORMATS
def test_a_check_refused_401_runs_the_full_login_with_the_file_s_device_token(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_file: WriteFile,
) -> None:
    write_file(harness_run, session_file)
    device_token = json.loads(session_file.read_bytes())["device_token"]
    http.get(CHECK_URL, status=401, json={"detail": "synthetic: token expired"})
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))
    support.answer_prompts(monkeypatch)

    logged_out_client.login(password=PLANTED_PASSWORD)

    assert requests_sent(http) == [
        ("GET", f"{CHECK_URL}?nonzero=true"),
        ("POST", TOKEN_URL),
        ("POST", TOKEN_URL),
    ]
    assert sent(http.calls[1])[2]["grant_type"] == "refresh_token"
    # The refused point dropped the stored authorization before the full login.
    assert "Authorization" not in http.calls[2].request.headers
    assert sent(http.calls[2])[2]["device_token"] == device_token
    saved = codec.decode(session_file.read_bytes())
    assert saved is not None
    assert (saved.access_token, saved.device_token) == (NEW_ACCESS_TOKEN, device_token)
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=session_file
    )


def test_a_refresh_only_file_runs_the_full_login_with_its_device_token_and_no_check(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(
        session_file, support.saved_record(access_token=None, username=USERNAME)
    )
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert requests_sent(http) == [("POST", TOKEN_URL), ("POST", TOKEN_URL)]
    assert sent(http.calls[0])[2]["grant_type"] == "refresh_token"
    assert sent(http.calls[1])[2]["device_token"] == PLANTED_DEVICE_TOKEN
    saved = codec.decode(session_file.read_bytes())
    assert saved is not None
    assert saved.access_token == NEW_ACCESS_TOKEN
    assert logged_out_client.get_login_state().kind is LoginKind.FULL


# An unusable file is logged without its content, and replaced


@pytest.mark.parametrize(
    "content",
    [
        f"not json {PLANTED_ACCESS_TOKEN}".encode(),
        json.dumps([PLANTED_ACCESS_TOKEN]).encode(),
        json.dumps({"token_type": "Bearer", "device_token": PLANTED_DEVICE_TOKEN}).encode(),
        json.dumps({"access_token": PLANTED_ACCESS_TOKEN}).encode(),
    ],
    ids=["not-json", "not-an-object", "no-token", "no-token-type"],
)
def test_an_unusable_file_is_logged_without_content_and_replaced_by_a_full_login(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    content: bytes,
) -> None:
    session_file.parent.mkdir()
    session_file.write_bytes(content)
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))

    with caplog.at_level(logging.DEBUG):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    unusable = [r for r in caplog.records if r.name == store.__name__]
    assert [r.levelno for r in unusable] == [logging.INFO]
    assert str(session_file) in unusable[0].getMessage()
    for record in caplog.records:
        assert PLANTED_ACCESS_TOKEN not in record.getMessage()
        assert PLANTED_DEVICE_TOKEN not in record.getMessage()
    assert requests_sent(http) == [("POST", TOKEN_URL)]
    assert sent(http.calls[0])[2]["device_token"] != PLANTED_DEVICE_TOKEN
    saved = codec.decode(session_file.read_bytes())
    assert saved is not None
    assert saved.access_token == NEW_ACCESS_TOKEN


# A check that fails other than by 401 raises; logged out, file kept


@pytest.mark.parametrize(
    "case",
    [
        ({"status": 500, "json": {"detail": "synthetic: server error"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
    ],
    ids=["500", "timeout"],
)
def test_a_check_that_fails_otherwise_raises_logged_out_with_the_file_kept(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    case: tuple[dict[str, Any], type[Exception]],
) -> None:
    reply, error = case
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    content = session_file.read_bytes()
    http.get(CHECK_URL, **reply)

    with pytest.raises(error) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    if isinstance(excinfo.value, RequestRefusedError):
        assert excinfo.value.status == 500
    assert {url for _, url in requests_sent(http)} == {f"{CHECK_URL}?nonzero=true"}
    assert session_file.read_bytes() == content
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert "Authorization" not in harness_run.client._state.headers()
    assert current_record(harness_run) is None
    count = len(http.calls)
    with pytest.raises(LoginRequiredError):
        logged_out_client.get_guarded()
    assert len(http.calls) == count


# A login that only reads a file leaves its mode


@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes: Windows has no 0600 or 0644 to check"
)
def test_a_stored_login_that_only_reads_the_file_leaves_its_mode(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record())
    session_file.chmod(0o644)
    support.accept_check(http)

    logged_out_client.login()

    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    assert stat.S_IMODE(session_file.stat().st_mode) == 0o644
