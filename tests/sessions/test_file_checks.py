"""The session file's privacy check on load, and the ``session_name`` refusal, on both clients.

A load of a session file group or others can read, or one the effective user doesn't own,
logs one WARNING naming the file and ``chmod 600`` and still uses it. The mode cases are
skipped where the platform has no POSIX modes; the owner cases patch the effective user, since
a test can't ``chown``. Each login runs through the harness on the suite mock, with the
session file in a temporary directory.
"""

import logging
import os
import re
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind
from greenrobin_stocks._core import files
from greenrobin_stocks._sessions import codec
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.sessions import support
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_PASSWORD,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    posix_files,
    privacy_warnings,
    token_answer,
)
from tests.support import posix_only

pytestmark = pytest.mark.unit

windows_separators_unused = posix_only("a backslash is a path separator on Windows")

READABLE = "readable by group or others"
NOT_OWNED = "not owned by the effective user"


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir)


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture(autouse=True)
def _warnings(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)


def stored_login(client: GuardedClient, http: HttpMock, session_file: Path) -> None:
    """Log in from the stored session and check the login used its record."""
    support.accept_check(http)

    client.login()

    assert client.get_login_state().kind is LoginKind.STORED_SESSION
    assert http.calls[0].request.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"


# A file others can read, or the user doesn't own, warns once and still loads


@posix_files
@pytest.mark.parametrize(
    ("mode", "foreign", "applies"),
    [
        pytest.param(0o644, False, [READABLE], id="0644"),
        pytest.param(0o640, False, [READABLE], id="0640"),
        pytest.param(0o600, True, [NOT_OWNED], id="0600-other-owner"),
        pytest.param(0o644, True, [READABLE, NOT_OWNED], id="0644-other-owner"),
    ],
)
def test_a_session_file_that_isnt_private_warns_once_and_loads(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    mode: int,
    foreign: bool,
    applies: list[str],
) -> None:
    # GIVEN a stored session whose file has the case's mode and owner
    support.write_session_file(session_file, support.saved_record())
    session_file.chmod(mode)
    if foreign:
        support.run_as_another_user(monkeypatch)

    stored_login(logged_out_client, http, session_file)

    # THEN one WARNING names the file, what applies and the fix
    [warning] = privacy_warnings(caplog)
    assert str(session_file) in warning
    assert "chmod 600" in warning
    assert [case for case in (READABLE, NOT_OWNED) if case in warning] == applies


@posix_files
def test_a_private_session_file_of_the_user_logs_no_warning(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    support.write_session_file(session_file, support.saved_record())

    stored_login(logged_out_client, http, session_file)

    assert privacy_warnings(caplog) == []


@posix_files
def test_a_root_owned_session_file_read_as_root_logs_no_warning(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    support.write_session_file(session_file, support.saved_record())
    support.run_as_root_owning(monkeypatch, session_file)

    stored_login(logged_out_client, http, session_file)

    assert privacy_warnings(caplog) == []


def test_without_posix_modes_a_loose_session_file_logs_no_warning(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a platform without POSIX modes, and a file whose mode would warn on POSIX
    monkeypatch.setattr(files, "_HAS_POSIX_MODES", False)
    support.write_session_file(session_file, support.saved_record())
    session_file.chmod(0o644)
    support.run_as_another_user(monkeypatch)

    stored_login(logged_out_client, http, session_file)

    assert privacy_warnings(caplog) == []


@posix_files
def test_a_full_login_over_a_loose_session_file_warns_once(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN a loose session file the login can't use, so it logs in in full and saves
    session_file.parent.mkdir()
    session_file.write_bytes(b"not a session")
    session_file.chmod(0o644)
    http.post(TOKEN_URL, json=token_answer())

    # WHEN the client logs in in full, reading the file once to try it and again to save
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN only the first read warns: the save's re-read is quiet, and the save leaves 0600
    assert logged_out_client.get_login_state().kind is LoginKind.FULL
    [warning] = privacy_warnings(caplog)
    assert str(session_file) in warning
    assert codec.decode(session_file.read_bytes()) is not None
    assert session_file.stat().st_mode & 0o777 == 0o600


# A session_name holding / or .. is refused before any file is touched


@pytest.mark.parametrize("name", ["a/b", "..", "x..y"])
@pytest.mark.parametrize("kind", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_a_session_name_holding_a_slash_or_two_dots_raises_value_error(
    tmp_path: Path, kind: type[Client] | type[AsyncClient], name: str
) -> None:
    session_path = tmp_path / "s"

    with pytest.raises(
        ValueError, match="^" + re.escape("session_name must hold no '/' and no '..'")
    ):
        kind(session_path=session_path, session_name=name)

    assert not session_path.exists()


@pytest.mark.parametrize("name", ["a\\b", "\\x"])
@pytest.mark.parametrize("kind", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_a_session_name_holding_the_systems_other_separator_raises_value_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: type[Client] | type[AsyncClient],
    name: str,
) -> None:
    # GIVEN Windows' separators: ``\`` and the alternative ``/``
    session_path = tmp_path / "s"
    monkeypatch.setattr(os, "sep", "\\")
    monkeypatch.setattr(os, "altsep", "/")

    with pytest.raises(
        ValueError,
        match="^" + re.escape("session_name must hold no '/' and no '\\' and no '..'"),
    ):
        kind(session_path=session_path, session_name=name)

    assert not session_path.exists()


@windows_separators_unused
def test_a_backslash_is_part_of_the_name_where_it_separates_nothing(tmp_path: Path) -> None:
    with Client(session_path=tmp_path, session_name="a\\b") as client:
        session_file = client._state.get(SessionState).settings.session_file

    assert session_file == tmp_path / "robinhooda\\b.session.json"


@pytest.mark.parametrize("name", ["", "-work", ".x", "a.b"])
def test_a_session_name_without_a_slash_or_two_dots_names_a_file_in_the_directory(
    tmp_path: Path, name: str
) -> None:
    with Client(session_path=tmp_path, session_name=name) as client:
        session_file = client._state.get(SessionState).settings.session_file

    assert session_file == tmp_path / f"robinhood{name}.session.json"
