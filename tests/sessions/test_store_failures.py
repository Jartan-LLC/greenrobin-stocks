"""A session file or lock file that can't be used raises ``OSError``, before any token is issued.

Each case runs on both clients through the harness. The failure is patched into the store's
read of the session file (``store._read``) or into the file lock (``locking._try_lock``): a file
the process may not read, or a lock that can't be taken, can't be made alike on every platform.
A save that fails after Robinhood issued the tokens only logs a WARNING; ``test_login_files``,
``test_renew`` and ``test_sharing_save_failure`` hold that side. A login with storing off uses
neither file, so neither failure stops it. Every token is synthetic.
"""

import errno
from pathlib import Path
from typing import Any, Protocol

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions import locking, store
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import GuardedClient
from tests.sessions.support import CHECK_URL, PLANTED_PASSWORD, TOKEN_URL, USERNAME

pytestmark = pytest.mark.unit

FAILURES = ("read", "lock")
LIFETIME = 3600
# A clock move that leaves the token inside renewal's margin, short of its expiry.
INSIDE_MARGIN = LIFETIME - 30
# A keep-alive age the session reaches well before renewal's margin.
KEEP_ALIVE_AGE = 600
CHECK = ("GET", f"{CHECK_URL}?nonzero=true")


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def store_session() -> bool:
    """The ``store_session`` setting; a case parametrizes it to turn storing off."""
    return True


@pytest.fixture
def keep_alive_age() -> object:
    """The ``keep_alive_age`` setting; ``"default"`` builds the clients without it."""
    return "default"


@pytest.fixture
def settings(session_dir: Path, store_session: bool, keep_alive_age: object) -> dict[str, Any]:
    chosen = {"session_path": session_dir, "store_session": store_session}
    if keep_alive_age == "default":
        return chosen
    return {**chosen, "keep_alive_age": keep_alive_age}


@pytest.fixture
def harness_clients(settings: dict[str, Any]) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(**settings)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    # A failure that fell through to a full login would ask on the terminal: that fails the case.
    support.refuse_prompts(monkeypatch)


@pytest.fixture(params=FAILURES)
def failure(request: pytest.FixtureRequest) -> str:
    """What fails: the store's read of the session file, or its file lock."""
    return request.param


class BreakStore(Protocol):
    """Make the store's ``failure`` happen, after ``passing`` uses that succeed."""

    def __call__(self, *, passing: int = ...) -> None: ...


@pytest.fixture
def break_store(monkeypatch: pytest.MonkeyPatch, failure: str) -> BreakStore:
    def break_it(*, passing: int = 0) -> None:
        module, name = (store, "_read") if failure == "read" else (locking, "_try_lock")
        original = getattr(module, name)
        uses = 0

        def failing(argument: Any, **options: Any) -> Any:
            nonlocal uses
            uses += 1
            if uses <= passing:
                return original(argument, **options)
            if failure == "read":
                raise PermissionError(errno.EACCES, "synthetic: permission denied")
            raise OSError(errno.ENOLCK, "synthetic: no locks available")

        monkeypatch.setattr(module, name, failing)

    return break_it


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def log_in_from_file(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    """Log in from a stored session issued now, then clear the mock."""
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=LIFETIME),
    )
    support.accept_check(http)
    client.login()
    http.reset()


# login(): the stored session's file or lock fails before anything is sent


def test_login_raises_oserror_and_sends_nothing_when_the_stored_session_cant_be_read(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN a stored session, and a store whose read of it or whose file lock fails
    support.write_session_file(session_file, support.saved_record())
    stored = session_file.read_bytes()
    break_store()

    # WHEN the caller logs in
    with pytest.raises(OSError, match="synthetic"):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN nothing was sent, the client is logged out, and the file is as it was
    assert http.calls == []
    assert not logged_out_client.get_login_state().logged_in
    assert session_file.read_bytes() == stored


def test_login_raises_oserror_before_the_refresh_when_the_refused_point_cant_use_the_file(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN a stored session whose check is refused 401, and a store that fails only when the
    # renewal at the refused point reads the file or takes its lock
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    stored = session_file.read_bytes()
    support.refuse_check(http)
    break_store(passing=1)

    # WHEN the caller logs in
    with pytest.raises(OSError, match="synthetic"):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN only the check was sent: no refresh and no full login, so no token was issued
    assert requests_sent(http) == [CHECK]
    assert not logged_out_client.get_login_state().logged_in
    assert session_file.read_bytes() == stored


@pytest.mark.parametrize("store_session", [False])
def test_with_storing_off_login_neither_reads_nor_locks_the_session_file(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN storing off, an existing session file, and a store whose read or file lock fails
    support.write_session_file(session_file, support.saved_record())
    stored = session_file.read_bytes()
    break_store()
    http.post(TOKEN_URL, json=support.token_answer())

    # WHEN the caller logs in
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN the full login went through, and the file is as it was
    assert requests_sent(http) == [("POST", TOKEN_URL)]
    assert logged_out_client.get_login_state().logged_in
    assert session_file.read_bytes() == stored


# refresh_token() and renewal during use: the file or lock fails before the refresh


def test_refresh_token_raises_oserror_and_sends_nothing_when_the_file_cant_be_used(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN a client logged in from a stored session, then a store that fails
    log_in_from_file(harness_run, client, http, session_file)
    stored = session_file.read_bytes()
    before = client._state.get(SessionState).current
    break_store()

    # WHEN the caller refreshes
    with pytest.raises(OSError, match="synthetic"):
        client.refresh_token()

    # THEN no refresh was sent, and the client, its session and the file are unchanged
    assert http.calls == []
    assert client.get_login_state().logged_in
    assert client._state.get(SessionState).current == before
    assert session_file.read_bytes() == stored


def test_a_call_due_for_renewal_raises_oserror_and_sends_nothing_when_the_file_cant_be_used(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN a client logged in from a stored session whose token the clock brought inside the
    # renewal margin, then a store that fails
    log_in_from_file(harness_run, client, http, session_file)
    stored = session_file.read_bytes()
    harness_run.clock.sleep(INSIDE_MARGIN)
    break_store()

    # WHEN the caller makes a guarded call
    with pytest.raises(OSError, match="synthetic"):
        client.fetch_sample()

    # THEN neither the refresh nor the call was sent, and the file is unchanged
    assert http.calls == []
    assert client.get_login_state().logged_in
    assert session_file.read_bytes() == stored


@pytest.mark.parametrize("keep_alive_age", [KEEP_ALIVE_AGE])
def test_a_call_due_for_the_keep_alive_raises_oserror_though_its_token_still_works(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    break_store: BreakStore,
) -> None:
    # GIVEN a client logged in from a stored session that reached its keep-alive age, far from
    # expiry, then a store that fails
    log_in_from_file(harness_run, client, http, session_file)
    stored = session_file.read_bytes()
    harness_run.clock.sleep(KEEP_ALIVE_AGE)
    break_store()

    # WHEN the caller makes a guarded call
    with pytest.raises(OSError, match="synthetic"):
        client.fetch_sample()

    # THEN neither the refresh nor the call was sent, and the client and the file are unchanged
    assert http.calls == []
    assert client.get_login_state().logged_in
    assert session_file.read_bytes() == stored
