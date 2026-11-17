"""Logout on both clients: it ends the login, sends nothing and leaves the session file.

Each case logs in through the harness with the token endpoint answering at once, on the
suite mock, with the session in a temporary directory.
"""

from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginRequiredError, LoginState
from tests.conftest import HttpMock
from tests.harness import HarnessRun, build_client
from tests.sessions import support
from tests.sessions.support import (
    GUARDED_URL,
    PLANTED_PASSWORD,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    token_answer,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir)


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


LOGGED_OUT = LoginState(logged_in=False, kind=None, session_file=None)


# AC-002-3: logout ends the login and sends nothing


def test_logout_ends_the_login_keeps_the_file_and_sends_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a logged-in client whose login stored its session
    http.post(TOKEN_URL, json=token_answer())
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    content = session_file.read_bytes()
    sent_before = len(http.calls)

    # WHEN it logs out
    logged_out_client.logout()

    # THEN it reads logged out, sent nothing, kept the file, and its guarded calls raise
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert len(http.calls) == sent_before
    assert session_file.read_bytes() == content
    assert "Authorization" not in harness_run.client._state.headers()
    with pytest.raises(LoginRequiredError):
        logged_out_client.get_guarded()
    assert len(http.calls) == sent_before


# AC-002-3b: logout is guarded


def test_logout_when_not_logged_in_raises_the_guard_s_exception(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    with pytest.raises(LoginRequiredError, match="logout can only be called when logged in"):
        logged_out_client.logout()

    assert http.calls == []


# AC-002-3c: one client's logout leaves another logged in


def test_one_client_s_logout_leaves_another_logged_in(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, tmp_path: Path
) -> None:
    other_http = HttpMock()
    other_http.post(TOKEN_URL, json=token_answer())
    other_http.get(GUARDED_URL, json={"ok": True})
    sync_cls, async_cls = support.clients_with(session_path=tmp_path / "other")
    other = build_client(
        sync_cls if harness_run.kind == "Client" else async_cls,
        handler=other_http.handle,
        logged_in=False,
    )
    support.call(other, "login", USERNAME, PLANTED_PASSWORD)
    http.post(TOKEN_URL, json=token_answer())
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    logged_out_client.logout()

    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert support.call(other, "get_login_state").logged_in
    assert support.call(other, "get_guarded") == {"ok": True}
