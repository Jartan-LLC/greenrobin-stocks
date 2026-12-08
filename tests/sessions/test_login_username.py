"""The username a session file records, and the login that refuses a file not its username's.

A login given a username refuses a file that records another username or none; a login given
no username uses any file. A full login's save leaves a file another username's session was
saved to since the login read it.

Each case runs on both clients through the harness, logged out, on the suite mock, with the
session file in a temporary directory. Every token and username is synthetic (``support``).
"""

import json
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    GreenrobinStocksError,
    LoginKind,
    LoginState,
    SessionUsernameMismatchError,
)
from tests.conftest import HttpMock
from tests.sessions import support
from tests.sessions.renewal_support import NEW_ACCESS_TOKEN, refresh_answer
from tests.sessions.support import (
    CHECK_URL,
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

OTHER_USERNAME = "user-Qm7Rd5"
LOGGED_OUT = LoginState(logged_in=False, kind=None, session_file=None)
# A mode no write of the store leaves, so a rewrite of the file shows.
LOOSE_MODE = 0o640


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir)


def stored(session_file: Path) -> dict[str, object]:
    return json.loads(session_file.read_bytes())


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


# A full login records its username; a token login records none


@pytest.mark.parametrize("given", [True, False], ids=["given", "prompted"])
def test_a_full_login_records_its_username_in_the_session_file(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    given: bool,
) -> None:
    support.answer_prompts(monkeypatch)
    http.post(TOKEN_URL, json=token_answer())

    if given:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    else:
        logged_out_client.login()

    assert stored(session_file)["username"] == USERNAME


def test_a_token_login_records_no_username(
    logged_out_client: GuardedClient, session_file: Path
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )

    assert "username" not in stored(session_file)


def test_a_stored_session_refreshed_at_login_keeps_its_username(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert stored(session_file)["access_token"] == NEW_ACCESS_TOKEN
    assert stored(session_file)["username"] == USERNAME


# Another username's file raises before anything is sent, and stays as it was


@pytest.mark.parametrize("other", [OTHER_USERNAME, f"{USERNAME}x"], ids=["other", "longer"])
def test_a_login_given_another_username_raises_sends_nothing_and_leaves_the_file(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    other: str,
) -> None:
    # GIVEN a session file a full login of USERNAME wrote, with a mode no write leaves
    support.refuse_prompts(monkeypatch)
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    if sys.platform != "win32":
        session_file.chmod(LOOSE_MODE)
    data, mode = session_file.read_bytes(), stat.S_IMODE(session_file.stat().st_mode)

    # WHEN a login is given another username
    with pytest.raises(SessionUsernameMismatchError) as raised:
        logged_out_client.login(other, PLANTED_PASSWORD)

    # THEN nothing was sent, the client is logged out, and the file is as it was
    assert http.calls == []
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert session_file.read_bytes() == data
    assert stat.S_IMODE(session_file.stat().st_mode) == mode
    # AND the exception names the file and the remedy, and neither username
    error = raised.value
    assert isinstance(error, GreenrobinStocksError)
    assert error.session_file == session_file
    message = str(error)
    assert str(session_file) in message
    assert "session_name" in message
    assert "session_path" in message
    assert USERNAME not in message
    assert other not in message


# The same username, whatever its case and spaces, or none given, uses the stored session


@pytest.mark.parametrize(
    "username",
    [USERNAME, USERNAME.upper(), f"  {USERNAME} ", None],
    ids=["same", "other-case", "spaces", "none-given"],
)
def test_a_login_given_the_recorded_username_uses_the_stored_session(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    username: str | None,
) -> None:
    support.refuse_prompts(monkeypatch)
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    data = session_file.read_bytes()
    support.accept_check(http)

    logged_out_client.login(username, PLANTED_PASSWORD)

    assert requests_sent(http) == [("GET", f"{CHECK_URL}?nonzero=true")]
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.STORED_SESSION, session_file=session_file
    )
    assert session_file.read_bytes() == data


# A file that records no username: a login given a username refuses it, one given none uses it


def write_token_login_file(client: GuardedClient, session_file: Path) -> None:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    client.logout()


def write_four_key_file(client: GuardedClient, session_file: Path) -> None:
    support.write_legacy_session_file(session_file)


WriteFile = Callable[[GuardedClient, Path], None]
FILES_WITHOUT_A_USERNAME = pytest.mark.parametrize(
    "write_file",
    [write_token_login_file, write_four_key_file],
    ids=["token-login-file", "four-key-file"],
)


@FILES_WITHOUT_A_USERNAME
@pytest.mark.parametrize("username", [USERNAME, OTHER_USERNAME])
def test_a_login_given_a_username_refuses_a_file_without_one(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_file: WriteFile,
    username: str,
) -> None:
    # GIVEN a session file that records no username
    support.refuse_prompts(monkeypatch)
    write_file(logged_out_client, session_file)
    assert "username" not in stored(session_file)
    data = session_file.read_bytes()

    # WHEN a login is given a username
    with pytest.raises(SessionUsernameMismatchError) as raised:
        logged_out_client.login(username, PLANTED_PASSWORD)

    # THEN nothing was sent, the client is logged out, and the file is as it was
    assert http.calls == []
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert session_file.read_bytes() == data
    assert raised.value.session_file == session_file
    assert username not in str(raised.value)


@FILES_WITHOUT_A_USERNAME
def test_a_login_given_no_username_uses_a_file_without_one(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_file: WriteFile,
) -> None:
    support.refuse_prompts(monkeypatch)
    write_file(logged_out_client, session_file)
    data = session_file.read_bytes()
    support.accept_check(http)

    logged_out_client.login()

    assert requests_sent(http) == [("GET", f"{CHECK_URL}?nonzero=true")]
    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    assert session_file.read_bytes() == data


# A username typed at the prompt is checked against the file's before the full login posts


def refuse_stored_session(http: HttpMock) -> None:
    """Refuse the stored session's check and its refresh, so the login goes on to a full one."""
    support.refuse_check(http)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})


def test_a_prompted_username_other_than_the_file_s_raises_before_the_full_login(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a session file of USERNAME that can't be used or refreshed
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    data = session_file.read_bytes()
    refuse_stored_session(http)
    asked = support.answer_prompts(monkeypatch, username=OTHER_USERNAME)

    # WHEN a login given no username is typed another username at the prompt
    with pytest.raises(SessionUsernameMismatchError):
        logged_out_client.login()

    # THEN no login was posted, the password wasn't asked, and the file is as it was
    assert requests_sent(http) == [("GET", f"{CHECK_URL}?nonzero=true"), ("POST", TOKEN_URL)]
    assert [prompt for prompt in asked if "assword" in prompt] == []
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert session_file.read_bytes() == data


@pytest.mark.parametrize(
    ("recorded", "typed"),
    [(USERNAME, f" {USERNAME.upper()}"), (None, OTHER_USERNAME)],
    ids=["same-username", "file-without-one"],
)
def test_a_prompted_username_the_file_allows_goes_on_to_the_full_login(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: str | None,
    typed: str,
) -> None:
    support.write_session_file(session_file, support.saved_record(username=recorded))
    refuse_stored_session(http)
    http.post(TOKEN_URL, json=token_answer())
    support.answer_prompts(monkeypatch, username=typed)

    logged_out_client.login()

    assert logged_out_client.get_login_state().kind is LoginKind.FULL
    assert stored(session_file)["username"] == typed


# A full login's save reads the file again: another username's session written since stays


def plant_during_the_password_prompt(
    monkeypatch: pytest.MonkeyPatch, session_file: Path, recorded: str | None
) -> None:
    """Write a session recording ``recorded`` while the full login asks for the password.

    The prompt comes after the login read the file and before it saves, as another login's
    save would while this one waits for its verification.
    """

    def fake_getpass(prompt: str = "Password: ") -> str:
        support.write_session_file(session_file, support.saved_record(username=recorded))
        return PLANTED_PASSWORD

    monkeypatch.setattr("getpass.getpass", fake_getpass)


def test_a_full_login_leaves_another_username_s_session_saved_meanwhile(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN no session file, and another account's login saving one during this full login
    plant_during_the_password_prompt(monkeypatch, session_file, OTHER_USERNAME)
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))

    # WHEN the full login of USERNAME comes to save its session
    with pytest.raises(SessionUsernameMismatchError) as raised:
        logged_out_client.login(USERNAME)

    # THEN the other account's file is as it was written, and the client is logged out
    assert stored(session_file)["username"] == OTHER_USERNAME
    assert stored(session_file)["access_token"] == PLANTED_ACCESS_TOKEN
    assert logged_out_client.get_login_state() == LOGGED_OUT
    assert raised.value.session_file == session_file


@pytest.mark.parametrize(
    "recorded", [f" {USERNAME.upper()}", None], ids=["same-username", "file-without-one"]
)
def test_a_full_login_replaces_a_session_saved_meanwhile_that_isn_t_another_username_s(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: str | None,
) -> None:
    plant_during_the_password_prompt(monkeypatch, session_file, recorded)
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))

    logged_out_client.login(USERNAME)

    assert logged_out_client.get_login_state().kind is LoginKind.FULL
    assert stored(session_file)["username"] == USERNAME
    assert stored(session_file)["access_token"] == NEW_ACCESS_TOKEN
