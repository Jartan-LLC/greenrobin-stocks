"""The session file a full login writes: private modes, its directories, its default place.

Each case runs ``login`` through the harness on both clients, logged out, with the token
endpoint answering at once. The mode cases set the umask themselves and are skipped on
Windows, which has no POSIX modes; the session directory is a temporary one unless the case
is about the default.
"""

import json
import logging
import os
import stat
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind, LoginState
from greenrobin_stocks._sessions import login as login_module
from greenrobin_stocks._sessions import store
from tests.conftest import HttpMock, sent
from tests.sessions import support
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    token_answer,
)

pytestmark = pytest.mark.unit

OLD_DEVICE_TOKEN = "dev-Old3z"  # noqa: S105 -- synthetic

posix_modes = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes: Windows has no 0600 or 0700 to check"
)


@pytest.fixture
def session_levels() -> tuple[str, ...] | None:
    """The session directory's levels below ``tmp_path``; ``None`` for the default directory."""
    return ("sessions",)


@pytest.fixture
def session_dir(tmp_path: Path, session_levels: tuple[str, ...] | None) -> Path:
    if session_levels is None:
        return Path(os.environ["HOME"]) / ".tokens"
    return tmp_path.joinpath(*session_levels)


@pytest.fixture
def settings() -> dict[str, Any]:
    """Constructor settings beside ``session_path``; a case parametrizes it to change them."""
    return {}


@pytest.fixture
def harness_clients(
    tmp_path: Path, session_levels: tuple[str, ...] | None, settings: dict[str, Any]
) -> tuple[type[Client], type[AsyncClient]]:
    path = None if session_levels is None else tmp_path.joinpath(*session_levels)
    return support.clients_with(session_path=path, **settings)


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@contextmanager
def umask(mask: int) -> Generator[None]:
    previous = os.umask(mask)
    try:
        yield
    finally:
        os.umask(previous)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def log_in(client: GuardedClient, http: HttpMock) -> None:
    http.post(TOKEN_URL, json=token_answer())
    client.login(USERNAME, PLANTED_PASSWORD)


# AC-003-1 and AC-003-1b: the file is 0600 after every write


@posix_modes
@pytest.mark.parametrize("mask", [0o022, 0o000], ids=["umask-022", "umask-000"])
def test_a_new_session_file_is_0600(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, mask: int
) -> None:
    with umask(mask):
        log_in(logged_out_client, http)

    assert mode(session_file) == 0o600


@posix_modes
@pytest.mark.parametrize("loose", [0o644, 0o666], ids=["0644", "0666"])
def test_an_existing_loose_session_file_is_0600_after_the_write(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, loose: int
) -> None:
    session_file.parent.mkdir()
    session_file.write_text(json.dumps({"token_type": "Bearer", "access_token": "acc-Old2y"}))
    session_file.chmod(loose)
    # The file holds an access token: its check is refused, so the full login writes it.
    support.refuse_check(http)

    with umask(0o000):
        log_in(logged_out_client, http)

    assert mode(session_file) == 0o600
    assert json.loads(session_file.read_bytes())["access_token"] == PLANTED_ACCESS_TOKEN


# AC-003-2 and AC-003-2b: directories the library creates are 0700, others keep their mode


@posix_modes
@pytest.mark.parametrize("session_levels", [("a", "b")])
def test_missing_directories_are_created_0700_and_the_parent_keeps_its_mode(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, tmp_path: Path
) -> None:
    tmp_path.chmod(0o755)

    with umask(0o022):
        log_in(logged_out_client, http)

    assert session_file.is_file()
    assert mode(tmp_path / "a") == 0o700
    assert mode(tmp_path / "a" / "b") == 0o700
    assert mode(tmp_path) == 0o755


@posix_modes
def test_an_existing_directory_keeps_its_mode(
    logged_out_client: GuardedClient, http: HttpMock, session_dir: Path
) -> None:
    session_dir.mkdir()
    session_dir.chmod(0o755)

    with umask(0o022):
        log_in(logged_out_client, http)

    assert mode(session_dir) == 0o755
    assert mode(session_dir / "robinhood.session.json") == 0o600


# AC-003-3 and AC-003-4: the default place; the write happens on every OS


@posix_modes
@pytest.mark.parametrize("session_levels", [None])
def test_without_a_session_path_the_file_is_in_home_tokens(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    home = Path(os.environ["HOME"])
    assert not (home / ".tokens").exists()

    with umask(0o022):
        log_in(logged_out_client, http)

    session_file = home / ".tokens" / "robinhood.session.json"
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=session_file
    )
    assert session_file.is_file()
    assert mode(home / ".tokens") == 0o700


@pytest.mark.parametrize("session_levels", [None, ("sessions",)], ids=["default", "set"])
def test_the_login_writes_the_session_file_on_every_os(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in(logged_out_client, http)

    record = store.decode(session_file.read_bytes())
    assert record is not None
    assert record.access_token == PLANTED_ACCESS_TOKEN


# AC-002-1e: storing off deletes an existing file and writes none


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_storing_off_deletes_the_file_and_writes_none(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    session_file.parent.mkdir()
    session_file.write_text(
        json.dumps(
            {"token_type": "Bearer", "access_token": "acc-Old3z", "device_token": OLD_DEVICE_TOKEN}
        )
    )

    log_in(logged_out_client, http)

    assert not session_file.exists()
    assert sent(http.calls[0])[2]["device_token"] != OLD_DEVICE_TOKEN
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=None
    )


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_storing_off_without_a_directory_creates_none(
    logged_out_client: GuardedClient, http: HttpMock, session_dir: Path
) -> None:
    log_in(logged_out_client, http)

    assert not session_dir.exists()
    assert logged_out_client.get_login_state().logged_in


# An unusable stored file goes to a full login with a new device token, and is replaced


@pytest.mark.parametrize(
    "content",
    [b"not json", json.dumps({"device_token": PLANTED_DEVICE_TOKEN}).encode()],
    ids=["not-json", "no-token"],
)
def test_an_unusable_file_is_logged_and_replaced_by_the_login_s_write(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    content: bytes,
) -> None:
    session_file.parent.mkdir()
    session_file.write_bytes(content)

    with caplog.at_level(logging.INFO, logger=store.__name__):
        log_in(logged_out_client, http)

    unusable = [r for r in caplog.records if r.name == store.__name__]
    assert [r.levelno for r in unusable] == [logging.INFO]
    assert str(session_file) in unusable[0].getMessage()
    assert sent(http.calls[0])[2]["device_token"] != PLANTED_DEVICE_TOKEN
    record = store.decode(session_file.read_bytes())
    assert record is not None
    assert record.access_token == PLANTED_ACCESS_TOKEN


# RQ-2: a save that fails warns once and leaves the client logged in


def test_a_failed_save_warns_naming_the_file_and_the_client_stays_logged_in(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_write(path: Path, data: bytes) -> None:
        raise OSError("synthetic: disk full")

    monkeypatch.setattr(store, "write_private", failing_write)

    with caplog.at_level(logging.WARNING, logger=login_module.__name__):
        log_in(logged_out_client, http)

    failed = [
        r
        for r in caplog.records
        if r.name == login_module.__name__ and r.msg == login_module.SAVE_FAILED
    ]
    assert [r.levelno for r in failed] == [logging.WARNING]
    assert str(session_file) in failed[0].getMessage()
    assert not session_file.exists()
    assert logged_out_client.get_login_state().logged_in
