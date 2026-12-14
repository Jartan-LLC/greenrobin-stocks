"""The token login on both clients: tokens the caller holds, no request, the stored file.

Each case runs ``login_with_tokens`` through the harness on a client that has not logged
in, on the suite mock, with the session file in a temporary directory. Every token is
synthetic (``support``).
"""

import inspect
import os
import stat
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind, LoginState
from greenrobin_stocks._request import RequestSettings
from greenrobin_stocks._sessions import codec
from greenrobin_stocks._sessions.hook import SessionHookImpl
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.harness import HarnessRun, build_client
from tests.sessions import support
from tests.sessions.support import (
    CHECK_URL,
    GUARDED_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    GuardedClient,
)

pytestmark = pytest.mark.unit

posix_modes = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes: Windows has no 0600 to check"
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
    # A token login asks nothing on the terminal: any prompt fails the test.
    support.refuse_prompts(monkeypatch)


@contextmanager
def umask(mask: int) -> Generator[None]:
    previous = os.umask(mask)
    try:
        yield
    finally:
        os.umask(previous)


def current_record(run: HarnessRun) -> SessionRecord:
    session = run.client._state.get(SessionState).current
    assert session is not None
    return session.record


def caller_record(
    run: HarnessRun,
    *,
    access_token: str | None = None,
    refresh_token: str | None = None,
    device_token: str | None = None,
    token_type: str = "Bearer",  # noqa: S107 -- a token type, not a secret
) -> SessionRecord:
    """The record a token login builds: the caller's tokens, age and lifetime unknown."""
    return SessionRecord(
        token_type=token_type,
        access_token=access_token,
        refresh_token=refresh_token,
        device_token=device_token,
        issued_at=None,
        expires_in=None,
        scope=None,
        username=None,
    )


# An access token logs in by token, sending nothing


@pytest.mark.parametrize("token_type", ["Bearer", "Synthetic"])
def test_an_access_token_logs_in_by_token_with_no_request_and_no_prompt(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    token_type: str,
) -> None:
    result = logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN, token_type=token_type
    )

    assert result is None
    assert http.calls == []
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.TOKEN, session_file=session_file
    )
    assert current_record(harness_run) == caller_record(
        harness_run, access_token=PLANTED_ACCESS_TOKEN, token_type=token_type
    )
    hook = harness_run.client._state.get(RequestSettings).session_hook
    assert isinstance(hook, SessionHookImpl)
    http.get(GUARDED_URL, json={"ok": True})
    assert logged_out_client.get_guarded() == {"ok": True}
    assert http.calls[0].request.headers["Authorization"] == f"{token_type} {PLANTED_ACCESS_TOKEN}"


# A refresh token alone logs in with no access token


@pytest.mark.parametrize("device_token", [None, PLANTED_DEVICE_TOKEN], ids=["no-device", "device"])
def test_a_refresh_token_alone_logs_in_by_token_with_no_authorization(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    device_token: str | None,
) -> None:
    logged_out_client.login_with_tokens(
        refresh_token=PLANTED_REFRESH_TOKEN, device_token=device_token
    )

    assert http.calls == []
    assert logged_out_client.get_login_state().kind is LoginKind.TOKEN
    assert "Authorization" not in harness_run.client._state.headers()
    assert current_record(harness_run) == caller_record(
        harness_run, refresh_token=PLANTED_REFRESH_TOKEN, device_token=device_token
    )


def test_both_tokens_log_in_by_token_with_the_access_token_s_authorization(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )

    assert http.calls == []
    assert harness_run.client._state.headers()["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert current_record(harness_run) == caller_record(
        harness_run,
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )


# The argument checks: refused before anything changes or is sent


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"access_token": "", "refresh_token": None},
        {"access_token": None, "refresh_token": ""},
        {"device_token": PLANTED_DEVICE_TOKEN},
    ],
    ids=["none", "empty-access", "empty-refresh", "device-only"],
)
def test_no_token_raises_value_error_naming_both_and_changes_nothing(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    arguments: dict[str, Any],
) -> None:
    logged_out_client.login_with_tokens(access_token=PLANTED_ACCESS_TOKEN)
    before = session_file.read_bytes()

    with pytest.raises(ValueError, match=r"access_token.*refresh_token"):
        logged_out_client.login_with_tokens(**arguments)

    assert http.calls == []
    assert logged_out_client.get_login_state().kind is LoginKind.TOKEN
    assert harness_run.client._state.headers()["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert session_file.read_bytes() == before


@pytest.mark.parametrize(
    "case",
    [
        ({"access_token": 5}, TypeError, "access_token"),
        ({"refresh_token": PLANTED_REFRESH_TOKEN.encode()}, TypeError, "refresh_token"),
        ({"access_token": PLANTED_ACCESS_TOKEN, "device_token": 7}, TypeError, "device_token"),
        ({"access_token": PLANTED_ACCESS_TOKEN, "token_type": None}, TypeError, "token_type"),
        ({"access_token": PLANTED_ACCESS_TOKEN, "token_type": ""}, ValueError, "token_type"),
    ],
    ids=["access-int", "refresh-bytes", "device-int", "type-none", "type-empty"],
)
def test_an_argument_of_the_wrong_type_or_empty_type_raises_naming_it(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    case: tuple[dict[str, Any], type[Exception], str],
) -> None:
    arguments, error, name = case
    with pytest.raises(error, match=name):
        logged_out_client.login_with_tokens(**arguments)

    assert http.calls == []
    assert not session_file.exists()
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=False, kind=None, session_file=None
    )


# Storing on writes a file another client logs in from; storing off writes none


def test_storing_on_writes_the_tokens_and_another_client_logs_in_from_them(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    session_file: Path,
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )

    assert http.calls == []
    assert codec.decode(session_file.read_bytes()) == current_record(harness_run)
    other_http = HttpMock()
    support.accept_check(other_http)
    sync_cls, async_cls = support.clients_with(session_path=session_dir)
    other = build_client(
        sync_cls if harness_run.kind == "Client" else async_cls,
        handler=other_http.handle,
        logged_in=False,
    )
    support.call(other, "login")
    assert support.call(other, "get_login_state") == LoginState(
        logged_in=True, kind=LoginKind.STORED_SESSION, session_file=session_file
    )
    assert [str(call.request.url) for call in other_http.calls] == [f"{CHECK_URL}?nonzero=true"]
    assert other_http.calls[0].request.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_storing_off_writes_no_file(
    logged_out_client: GuardedClient, http: HttpMock, session_dir: Path
) -> None:
    logged_out_client.login_with_tokens(access_token=PLANTED_ACCESS_TOKEN)

    assert http.calls == []
    assert not session_dir.exists()
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.TOKEN, session_file=None
    )


# The token login's write leaves the file 0600


@posix_modes
@pytest.mark.parametrize(
    ("mask", "existing"),
    [(0o022, None), (0o000, None), (0o000, 0o644)],
    ids=["umask-022", "umask-000", "existing-0644"],
)
def test_the_token_login_s_write_is_0600(
    logged_out_client: GuardedClient, session_file: Path, mask: int, existing: int | None
) -> None:
    if existing is not None:
        support.write_session_file(session_file, support.saved_record())
        session_file.chmod(existing)

    with umask(mask):
        logged_out_client.login_with_tokens(refresh_token=PLANTED_REFRESH_TOKEN)

    assert stat.S_IMODE(session_file.stat().st_mode) == 0o600
    saved = codec.decode(session_file.read_bytes())
    assert saved is not None
    assert (saved.access_token, saved.refresh_token) == (None, PLANTED_REFRESH_TOKEN)


# No mfa_code; the signature


def test_the_token_login_takes_no_mfa_code_and_passing_it_sends_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    for cls in (Client, AsyncClient):
        signature = inspect.signature(cls.login_with_tokens)
        parameters = list(signature.parameters.values())[1:]
        assert [(p.name, p.kind, p.default) for p in parameters] == [
            ("access_token", inspect.Parameter.KEYWORD_ONLY, None),
            ("refresh_token", inspect.Parameter.KEYWORD_ONLY, None),
            ("device_token", inspect.Parameter.KEYWORD_ONLY, None),
            ("token_type", inspect.Parameter.KEYWORD_ONLY, "Bearer"),
        ]
        assert signature.return_annotation in (None, "None")
    assert inspect.iscoroutinefunction(AsyncClient.login_with_tokens)

    with pytest.raises(TypeError, match="mfa_code"):
        logged_out_client.login_with_tokens(access_token=PLANTED_ACCESS_TOKEN, mfa_code="1")  # pyright: ignore[reportCallIssue] -- the removed parameter is the test

    assert http.calls == []
    assert not logged_out_client.get_login_state().logged_in
