"""The session file a full login writes: private modes, its directories, its default place.

Each case runs ``login`` through the harness on both clients, logged out, with the token
endpoint answering at once. The mode cases set the umask themselves and are skipped on
Windows, which has no POSIX modes; the session directory is a temporary one unless the case
is about the default.
"""

import errno
import json
import logging
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind, LoginState, RequestRefusedError
from greenrobin_stocks._sessions import codec, login as login_module, store
from tests.conftest import HttpMock, sent
from tests.sessions import support
from tests.sessions.renewal_support import OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, refresh_answer
from tests.sessions.support import (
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
from tests.support import posix_only

pytestmark = pytest.mark.unit

OLD_DEVICE_TOKEN = "dev-Old3z"  # noqa: S105 -- synthetic

posix_modes = posix_only("POSIX file modes: Windows has no 0600 or 0700 to check")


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
    """Constructor settings beside ``session_dir``; a case parametrizes it to change them."""
    return {}


@pytest.fixture
def harness_clients(
    tmp_path: Path, session_levels: tuple[str, ...] | None, settings: dict[str, Any]
) -> tuple[type[Client], type[AsyncClient]]:
    path = None if session_levels is None else tmp_path.joinpath(*session_levels)
    return support.clients_with(session_dir=path, **settings)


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


# The file is 0600 after every write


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
    session_file.write_text(
        json.dumps({"token_type": "Bearer", "access_token": "acc-Old2y", "username": USERNAME})
    )
    session_file.chmod(loose)
    # The file holds an access token: its check is refused, so the full login writes it.
    support.refuse_check(http)

    with umask(0o000):
        log_in(logged_out_client, http)

    assert mode(session_file) == 0o600
    assert json.loads(session_file.read_bytes())["access_token"] == PLANTED_ACCESS_TOKEN


# Directories the library creates are 0700, others keep their mode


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


# The default place; the write happens on every OS


@posix_modes
@pytest.mark.parametrize("session_levels", [None])
def test_without_a_session_dir_the_file_is_in_home_tokens(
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

    record = codec.decode(session_file.read_bytes())
    assert record is not None
    assert record.access_token == PLANTED_ACCESS_TOKEN


# A session directory that names an existing file builds; storing on, login raises OSError


@pytest.fixture
def file_in_the_directory_s_place(session_dir: Path) -> bytes:
    """A file where the session directory goes, made before the case's client is built."""
    data = b"synthetic"
    session_dir.write_bytes(data)
    return data


def test_a_session_directory_naming_a_file_builds_and_login_raises_sending_nothing(
    file_in_the_directory_s_place: bytes,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
) -> None:
    # GIVEN a client built with its session directory naming an existing file (the file fixture
    # comes first among the case's arguments, so the file exists before the client is built)
    http.post(TOKEN_URL, json=token_answer())

    # WHEN it logs in with storing on, THEN the session file's lock can't be made
    with pytest.raises(OSError):  # noqa: PT011 -- the OS picks the subclass
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # AND nothing was sent, the file is as it was, and the client is logged out
    assert http.calls == []
    assert session_dir.read_bytes() == file_in_the_directory_s_place
    assert not logged_out_client.get_login_state().logged_in


# Storing off leaves an existing file as it was and writes none


def write_old_session(session_file: Path) -> bytes:
    """Write a session file with an old device token; return its bytes."""
    session_file.parent.mkdir()
    session_file.write_text(
        json.dumps(
            {"token_type": "Bearer", "access_token": "acc-Old3z", "device_token": OLD_DEVICE_TOKEN}
        )
    )
    return session_file.read_bytes()


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_storing_off_leaves_an_existing_file_as_it_was_and_writes_none(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN storing off and an existing session file
    stored = write_old_session(session_file)

    log_in(logged_out_client, http)

    # THEN a full login with a new device token, and the file and its directory as they were
    assert sent(http.calls[0])[2]["device_token"] != OLD_DEVICE_TOKEN
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=None
    )
    assert session_file.read_bytes() == stored
    assert list(session_file.parent.iterdir()) == [session_file]


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_a_refused_storing_off_login_leaves_an_existing_file_as_it_was(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN storing off, an existing session file, and a login Robinhood refuses
    stored = write_old_session(session_file)
    http.post(TOKEN_URL, status=400, json={"detail": "synthetic: wrong password"})

    with pytest.raises(RequestRefusedError):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN the client is logged out, and the file and its directory are as they were
    assert not logged_out_client.get_login_state().logged_in
    assert session_file.read_bytes() == stored
    assert list(session_file.parent.iterdir()) == [session_file]


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_storing_off_token_login_renewals_and_logout_leave_an_existing_file_as_it_was(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN storing off, an existing session file, and a client logged in from tokens
    stored = write_old_session(session_file)
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    http.get(GUARDED_URL, status=401, json={"detail": "synthetic: token refused"})
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(GUARDED_URL, json={})
    http.post(
        TOKEN_URL,
        json=refresh_answer(access_token=OTHER_ACCESS_TOKEN, refresh_token=OTHER_REFRESH_TOKEN),
    )

    # WHEN a call answered 401 renews the session, the caller refreshes it, then logs out
    logged_out_client.get_guarded()
    logged_out_client.refresh_token()
    logged_out_client.logout()

    # THEN both refreshes were sent, and the file and its directory are as they were
    assert [str(call.request.url) for call in http.calls] == [
        GUARDED_URL,
        TOKEN_URL,
        GUARDED_URL,
        TOKEN_URL,
    ]
    assert session_file.read_bytes() == stored
    assert list(session_file.parent.iterdir()) == [session_file]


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
    record = codec.decode(session_file.read_bytes())
    assert record is not None
    assert record.access_token == PLANTED_ACCESS_TOKEN


# A save that fails warns once and leaves the client logged in


def test_a_failed_save_warns_naming_the_file_and_the_client_stays_logged_in(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_write(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "synthetic: disk full")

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
    assert "synthetic: disk full" in failed[0].getMessage()
    assert not session_file.exists()
    assert logged_out_client.get_login_state().logged_in
