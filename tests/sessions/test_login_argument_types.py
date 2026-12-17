"""``login`` refuses an argument of the wrong type before it changes anything.

Each case runs on both clients through the harness, on the suite mock, with the session file in
a temporary directory: once on a client logged in from a stored session, once on a client
logged out with no session file. The refused call sends nothing, asks nothing, logs nothing at
WARNING, and leaves the login state and the session directory as they were. Every token and
username is synthetic (``support``).
"""

import logging
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind
from tests.conftest import HttpMock
from tests.sessions import support
from tests.sessions.support import PLANTED_GR_TOKEN, PLANTED_PASSWORD, USERNAME, GuardedClient

pytestmark = pytest.mark.unit

# Each wrong value, and the type its message names.
WRONG = [
    ("username", 7, "a str or None", "int"),
    ("password", 7, "a str or None", "int"),
    ("gr_token", 7, "a str or None", "int"),
    ("force_sms", 1, "a bool", "int"),
    ("force_sms", "yes", "a bool", "str"),
]
WRONG_IDS = [f"{name}={value!r}" for name, value, _, _ in WRONG]


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir)


def directory_state(directory: Path) -> dict[str, bytes]:
    """Every file in ``directory`` by name, with its bytes; empty when there is no directory."""
    if not directory.exists():
        return {}
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir())}


@pytest.mark.parametrize("stored", [True, False], ids=["logged-in-stored", "logged-out-no-file"])
@pytest.mark.parametrize(("name", "value", "expected", "got"), WRONG, ids=WRONG_IDS)
def test_a_wrong_argument_type_raises_type_error_before_anything_changes(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    stored: bool,
    name: str,
    value: object,
    expected: str,
    got: str,
) -> None:
    # GIVEN a client logged in from a stored session file, or a logged-out client with none
    if stored:
        support.write_session_file(
            session_dir / "robinhood.session.json", support.saved_record(username=USERNAME)
        )
        support.accept_check(http)
        logged_out_client.login(USERNAME, PLANTED_PASSWORD, gr_token=PLANTED_GR_TOKEN)
        assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    support.refuse_prompts(monkeypatch)
    calls, state = len(http.calls), logged_out_client.get_login_state()
    files = directory_state(session_dir)
    caplog.clear()
    arguments: dict[str, Any] = {
        "username": USERNAME,
        "password": PLANTED_PASSWORD,
        "gr_token": PLANTED_GR_TOKEN,
        "force_sms": False,
    }
    arguments[name] = value

    # WHEN one argument has a type login doesn't take
    with pytest.raises(TypeError) as raised:
        logged_out_client.login(**arguments)

    # THEN the message names it, and nothing was sent, logged or changed
    assert str(raised.value) == f"{name} must be {expected}, not {got}"
    assert len(http.calls) == calls
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert logged_out_client.get_login_state() == state
    assert directory_state(session_dir) == files
