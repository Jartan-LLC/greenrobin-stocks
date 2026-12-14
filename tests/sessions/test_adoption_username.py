"""A renewal adopts a pair from the session file only when it records the client's username.

A client logged in with a username (a full login here) that finds, at its renewal, a pair
another sharer saved for another username, or one recording none, raises
``SessionUsernameMismatchError`` before sending anything, and leaves the file and its own
session as they were. Its own username's pair, compared as ``login`` compares them, is adopted.
A client logged in by token knows no username and adopts any pair. The refused client's next
``login`` with its username refuses that file too. A token login that replaces
a file recording a username logs a WARNING naming none, and one that can't read the file
replaces nothing.

Each case runs on a ``Client`` and on an ``AsyncClient``, renewing through ``refresh_token()``
and through a call answered 401. Every token and username is synthetic (``support``,
``renewal_support``).
"""

import errno
import logging
from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    LoginState,
    SessionUsernameMismatchError,
)
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    ANSWER_EXPIRES_IN,
    ANSWER_SCOPE,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    SAMPLE_URL,
    GuardedClient,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_GR_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
)

pytestmark = pytest.mark.unit

OTHER_USERNAME = "user-Qm7Rd5"
LOGIN_LOGGER = "greenrobin_stocks._sessions.login"
SAMPLE_ANSWER = {"ok": True}
TRIGGERS = ("refresh_token", "401")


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


def log_in_with_username(client: GuardedClient, http: HttpMock) -> None:
    http.post(TOKEN_URL, json=support.token_answer())
    client.login(USERNAME, PLANTED_PASSWORD, gr_token=PLANTED_GR_TOKEN)


def log_in_by_token(client: GuardedClient) -> None:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )


def save_sharers_pair(session_file: Path, harness_run: HarnessRun, username: str | None) -> None:
    """Another sharer's pair in the file, issued now, recorded for ``username``."""
    support.write_session_file(
        session_file,
        SessionRecord(
            token_type="Bearer",  # noqa: S106 -- a token type, not a secret
            access_token=OTHER_ACCESS_TOKEN,
            refresh_token=OTHER_REFRESH_TOKEN,
            device_token=PLANTED_DEVICE_TOKEN,
            issued_at=harness_run.clock.now(),
            expires_in=ANSWER_EXPIRES_IN,
            scope=ANSWER_SCOPE,
            username=username,
        ),
    )


def renew(client: GuardedClient, http: HttpMock, trigger: str) -> None:
    """Make the client renew: by ``refresh_token()``, or by a call its token is refused for."""
    if trigger == "refresh_token":
        client.refresh_token()
        return
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.get(SAMPLE_URL, json=SAMPLE_ANSWER)
    assert client.fetch_sample() == SAMPLE_ANSWER


def authorization(harness_run: HarnessRun) -> str | None:
    return harness_run.client._state.headers().get("Authorization")


# A username's client refuses another username's pair, or one recording none


@pytest.mark.parametrize("trigger", TRIGGERS)
@pytest.mark.parametrize("found", [OTHER_USERNAME, None], ids=["other-username", "no-username"])
def test_a_username_client_refuses_a_pair_not_its_own(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    found: str | None,
    trigger: str,
) -> None:
    # GIVEN a client logged in as USERNAME, and then another sharer's pair in the file,
    # recorded for another username or for none
    log_in_with_username(logged_out_client, http)
    save_sharers_pair(session_file, harness_run, found)
    data = session_file.read_bytes()
    session = harness_run.client._state.get(SessionState).current
    sent_before = len(http.calls)

    with pytest.raises(SessionUsernameMismatchError) as raised:
        renew(logged_out_client, http, trigger)

    # THEN no refresh was sent (on a 401, only the refused call itself went out)
    sent = http.calls[sent_before:]
    assert renewal_support.refresh_posts(sent) == []
    assert len(sent) == (0 if trigger == "refresh_token" else 1)
    # AND the file and the client's session are as they were
    assert session_file.read_bytes() == data
    assert harness_run.client._state.get(SessionState).current is session
    assert authorization(harness_run) == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=session_file
    )
    # AND the exception names the file and no username
    assert raised.value.session_file == session_file
    assert USERNAME not in str(raised.value)
    assert OTHER_USERNAME not in str(raised.value)


def test_a_username_client_refused_a_token_login_s_pair_is_refused_by_its_next_login_too(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
) -> None:
    # GIVEN a client logged in as USERNAME whose renewal raised on a token login's pair
    log_in_with_username(logged_out_client, http)
    save_sharers_pair(session_file, harness_run, None)
    data = session_file.read_bytes()
    with pytest.raises(SessionUsernameMismatchError):
        renew(logged_out_client, http, "refresh_token")
    sent_before = len(http.calls)

    # WHEN it logs in again with its username, as a restarted job does
    with pytest.raises(SessionUsernameMismatchError):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD, gr_token=PLANTED_GR_TOKEN)

    # THEN nothing was sent, the client is logged out, and the file is as it was
    assert http.calls[sent_before:] == []
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=False, kind=None, session_file=None
    )
    assert session_file.read_bytes() == data


# A username's client adopts its own username's pair


@pytest.mark.parametrize("trigger", TRIGGERS)
@pytest.mark.parametrize(
    "found", [USERNAME, f"  {USERNAME.upper()} "], ids=["same", "other-case-and-spaces"]
)
def test_a_username_client_adopts_its_own_pair(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    found: str,
    trigger: str,
) -> None:
    log_in_with_username(logged_out_client, http)
    save_sharers_pair(session_file, harness_run, found)

    renew(logged_out_client, http, trigger)

    assert renewal_support.refresh_posts(http.calls) == []
    assert authorization(harness_run) == f"Bearer {OTHER_ACCESS_TOKEN}"


# A token client adopts any pair


@pytest.mark.parametrize("trigger", TRIGGERS)
@pytest.mark.parametrize(
    "found", [USERNAME, OTHER_USERNAME, None], ids=["a-username", "another-username", "none"]
)
def test_a_token_client_adopts_any_pair(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    found: str | None,
    trigger: str,
) -> None:
    log_in_by_token(logged_out_client)
    save_sharers_pair(session_file, harness_run, found)

    renew(logged_out_client, http, trigger)

    assert renewal_support.refresh_posts(http.calls) == []
    assert authorization(harness_run) == f"Bearer {OTHER_ACCESS_TOKEN}"


# A token login over a file recording a username logs a WARNING naming none


def warnings_logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGIN_LOGGER and record.levelno == logging.WARNING
    ]


def test_a_token_login_over_a_file_recording_a_username_logs_a_warning(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN a session file a full login of USERNAME wrote
    log_in_with_username(logged_out_client, http)
    caplog.clear()

    # WHEN a token login replaces it
    with caplog.at_level(logging.WARNING, logger=LOGIN_LOGGER):
        log_in_by_token(logged_out_client)

    # THEN one WARNING names the file and says what follows, naming no username
    [message] = warnings_logged(caplog)
    assert str(session_file) in message
    assert "SessionUsernameMismatchError" in message
    assert USERNAME not in message
    # AND the file holds the token login's session
    assert logged_out_client.get_login_state().kind is LoginKind.TOKEN
    assert b"username" not in session_file.read_bytes()


@pytest.mark.parametrize("existing", ["token-login-file", "no-file"])
def test_a_token_login_over_a_file_recording_no_username_logs_no_warning(
    logged_out_client: GuardedClient,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    existing: str,
) -> None:
    if existing == "token-login-file":
        log_in_by_token(logged_out_client)
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger=LOGIN_LOGGER):
        log_in_by_token(logged_out_client)

    assert warnings_logged(caplog) == []
    assert session_file.exists()


def test_a_token_login_that_cant_read_the_file_logs_the_save_warning_and_leaves_it(
    logged_out_client: GuardedClient,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a session file the store's read of fails
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    data = session_file.read_bytes()

    def refuse(path: Path, *, quiet: bool) -> bytes:
        raise PermissionError(errno.EACCES, "synthetic: permission denied")

    monkeypatch.setattr(store, "_read", refuse)

    # WHEN a token login would replace it
    with caplog.at_level(logging.WARNING, logger=LOGIN_LOGGER):
        log_in_by_token(logged_out_client)

    # THEN the client is logged in, the file is as it was, and one WARNING says why
    assert logged_out_client.get_login_state().kind is LoginKind.TOKEN
    assert session_file.read_bytes() == data
    [message] = warnings_logged(caplog)
    assert "could not be saved" in message
    assert "synthetic: permission denied" in message
