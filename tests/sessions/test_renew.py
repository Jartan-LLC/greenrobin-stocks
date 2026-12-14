"""``renew``'s checks in their order, its record, its locks and its failed save, on both clients.

Each case logs the harness's client in from tokens (``login_with_tokens``, which sends
nothing and, storing on, saves the file), then runs ``renew`` itself through the client's
driver, as a trigger would. Every token is synthetic (``support``, ``renewal_support``).
"""

import asyncio
import errno
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    FullLoginRequiredError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
)
from greenrobin_stocks._core import LockHandle, Routine, drivers
from greenrobin_stocks._core import lock as core_lock
from greenrobin_stocks._sessions import codec, renewal
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import RenewalOutcome, Session, SessionState, Trigger
from tests.conftest import HttpMock
from tests.harness import CLIENT_KINDS, HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    GuardedClient,
    pair_record,
    refresh_answer,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
)

pytestmark = pytest.mark.unit

# A pair this client rotated away from, which its file still holds after a failed save.
RETIRED = pair_record("acc-Rt5Gv0", "ref-Rt2Nc7")
EARLIER_DEAD = pair_record("acc-Dd9Xe4", "ref-Dd1Jw6")


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def settings(session_dir: Path) -> dict[str, Any]:
    return {"session_path": session_dir}


@pytest.fixture
def harness_clients(settings: dict[str, Any]) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(**settings)


def log_in(client: GuardedClient, **tokens: str | None) -> SessionRecord:
    """Log ``client`` in from the planted tokens, ``tokens`` replacing any; return its record."""
    given = {
        "access_token": PLANTED_ACCESS_TOKEN,
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
        **tokens,
    }
    client.login_with_tokens(
        access_token=given["access_token"],
        refresh_token=given["refresh_token"],
        device_token=given["device_token"],
    )
    return session(client).record


def session(client: GuardedClient) -> Session:
    current = client._state.get(SessionState).current
    assert current is not None
    return current


def run_renew(
    client: GuardedClient, stale: SessionRecord, trigger: Trigger = Trigger.REFRESH_TOKEN
) -> RenewalOutcome:
    return support.run_on(client, lambda state: renew(state, stale, trigger))


def authorization(client: GuardedClient) -> str | None:
    return client._state.headers().get("Authorization")


def renewal_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == renewal.__name__]


# Step 1: the current pair already differs from ``stale``


def test_a_stale_pair_no_longer_current_returns_with_no_load_and_no_request(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a client whose current pair has moved on, and a file holding yet another pair
    stale = log_in(logged_out_client)
    newer = Session(
        pair_record(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN),
        session(logged_out_client).kind,
        session_file,
    )
    logged_out_client._state.get(SessionState)._set_current(newer)
    support.write_session_file(session_file, pair_record(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN))

    run_renew(logged_out_client, stale)

    # THEN nothing was sent and the file's pair was not read into the client
    assert http.calls == []
    assert session(logged_out_client) == newer


# Step 2: a file pair new to the client is adopted; the one it last synced is not


def test_a_different_file_pair_is_adopted_with_no_request(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    stale = log_in(logged_out_client)
    sessions = logged_out_client._state.get(SessionState)
    sessions._set_current(replace(session(logged_out_client), dead=EARLIER_DEAD))
    other = pair_record(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN)
    support.write_session_file(session_file, other)

    with caplog.at_level(logging.DEBUG):
        run_renew(logged_out_client, stale)

    assert http.calls == []
    adopted = session(logged_out_client)
    assert (adopted.record, adopted.dead, adopted.synced) == (other, None, other)
    assert adopted.session_file == session_file
    assert authorization(logged_out_client) == f"Bearer {OTHER_ACCESS_TOKEN}"
    assert [r.levelno for r in renewal_records(caplog)] == [logging.INFO]
    assert str(session_file) in renewal_records(caplog)[0].getMessage()


def test_a_file_still_holding_the_pair_the_client_last_synced_is_not_adopted_and_the_refresh_goes_out(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a client that rotated away from RETIRED, whose file still holds it (a failed save)
    stale = log_in(logged_out_client)
    sessions = logged_out_client._state.get(SessionState)
    sessions._set_current(replace(session(logged_out_client), synced=RETIRED))
    support.write_session_file(session_file, RETIRED)
    http.post(TOKEN_URL, json=refresh_answer())

    run_renew(logged_out_client, stale)

    # THEN it refreshed from its own pair, and that save repaired the file
    assert len(renewal_support.refresh_posts(http.calls)) == 1
    renewed = session(logged_out_client)
    assert renewed.record.access_token == NEW_ACCESS_TOKEN
    assert renewed.synced == renewed.record
    repaired = codec.decode(session_file.read_bytes())
    assert repaired is not None
    assert repaired.access_token == NEW_ACCESS_TOKEN


# Steps 3 and 4: a dead pair, or one that can't be refreshed, raises with nothing sent


def test_a_pair_marked_dead_raises_with_nothing_sent(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    stale = log_in(logged_out_client)
    logged_out_client._state.get(SessionState)._set_current(
        replace(session(logged_out_client), dead=stale)
    )

    with pytest.raises(FullLoginRequiredError):
        run_renew(logged_out_client, stale)

    assert http.calls == []
    assert harness_run.client._state.logged_in


@pytest.mark.parametrize(
    "tokens",
    [{"refresh_token": None}, {"device_token": None}],
    ids=["no-refresh-token", "no-device-token"],
)
def test_a_pair_that_can_t_be_refreshed_is_marked_dead_and_raises_with_nothing_sent(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    tokens: dict[str, str | None],
) -> None:
    stale = log_in(logged_out_client, **tokens)
    content = session_file.read_bytes()

    with pytest.raises(FullLoginRequiredError):
        run_renew(logged_out_client, stale)

    assert http.calls == []
    marked = session(logged_out_client)
    assert (marked.record, marked.dead) == (stale, stale)
    # The login flag, the header and the file stay as they were.
    assert harness_run.client._state.logged_in
    assert authorization(logged_out_client) == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert session_file.read_bytes() == content


# Step 5: the refresh, its record, and each outcome


def test_a_successful_refresh_rotates_the_pair_and_records_the_saved_one_as_synced(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    stale = log_in(logged_out_client)
    logged_out_client._state.get(SessionState)._set_current(
        replace(session(logged_out_client), dead=EARLIER_DEAD)
    )
    http.post(TOKEN_URL, json=refresh_answer())
    harness_run.clock.sleep(30)

    # The trigger is any str: the public refresh will pass its own name.
    with caplog.at_level(logging.DEBUG):
        run_renew(logged_out_client, stale, Trigger.REFRESH_TOKEN)

    renewed = session(logged_out_client)
    assert renewed.record == SessionRecord(
        token_type="Bearer",  # noqa: S106 -- a token type, not a secret
        access_token=NEW_ACCESS_TOKEN,
        refresh_token=NEW_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
        issued_at=harness_run.clock.now(),
        expires_in=renewal_support.ANSWER_EXPIRES_IN,
        scope=renewal_support.ANSWER_SCOPE,
        username=None,
    )
    assert (renewed.synced, renewed.dead) == (renewed.record, None)
    assert authorization(logged_out_client) == f"Bearer {NEW_ACCESS_TOKEN}"
    assert codec.decode(session_file.read_bytes()) == renewed.record
    assert [r.levelno for r in renewal_records(caplog)] == [logging.INFO]


def test_an_answer_without_a_token_type_keeps_the_stale_one(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    stale = log_in(logged_out_client)
    answer = refresh_answer()
    del answer["token_type"]
    http.post(TOKEN_URL, json=answer)

    run_renew(logged_out_client, stale)

    assert session(logged_out_client).record.token_type == stale.token_type


def test_a_failed_save_keeps_the_new_pair_the_old_file_and_logs_one_warning(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GIVEN a refresh Robinhood accepts, and a session file that can't be written
    stale = log_in(logged_out_client)
    content = session_file.read_bytes()
    http.post(TOKEN_URL, json=refresh_answer())

    def unwritable(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "synthetic: disk full")

    monkeypatch.setattr("greenrobin_stocks._sessions.store.write_private", unwritable)

    # WHEN the renewal runs, THEN it returns
    with caplog.at_level(logging.DEBUG):
        run_renew(logged_out_client, stale)

    # The new pair in memory and in the header, the file's bytes and its synced pair kept.
    renewed = session(logged_out_client)
    assert (renewed.record.access_token, renewed.synced) == (NEW_ACCESS_TOKEN, stale)
    assert authorization(logged_out_client) == f"Bearer {NEW_ACCESS_TOKEN}"
    assert session_file.read_bytes() == content
    warnings = [r for r in renewal_records(caplog) if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert str(session_file) in message
    assert "synthetic: disk full" in message
    assert "full login" in message
    for value in renewal_support.PLANTED:
        assert value not in message


@pytest.mark.parametrize(
    "case",
    [
        ({"status": 400, "json": {"error": "invalid_grant"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        (
            {"body": httpx2.RemoteProtocolError("synthetic: disconnected without an answer")},
            ConnectionFailedError,
        ),
        ({"json": {"token_type": "Bearer"}}, None),
    ],
    ids=["refused", "timeout", "broken-connection", "malformed"],
)
def test_a_failed_refresh_marks_the_pair_dead_and_raises_with_the_request_s_cause(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    case: tuple[dict[str, Any], type[Exception] | None],
) -> None:
    reply, cause = case
    stale = log_in(logged_out_client)
    content = session_file.read_bytes()
    http.post(TOKEN_URL, **reply)

    with pytest.raises(FullLoginRequiredError) as excinfo:
        run_renew(logged_out_client, stale)

    raised = excinfo.value
    assert raised.__context__ is None
    if cause is None:
        assert raised.__cause__ is None
    else:
        assert type(raised.__cause__) is cause
    if isinstance(raised.__cause__, RequestRefusedError):
        assert (raised.__cause__.status, raised.__cause__.body) == (400, {"error": "invalid_grant"})
    # Sent once, never resent; the pair dead, the flag, the header and the file unchanged.
    assert len(renewal_support.refresh_posts(http.calls)) == 1
    assert session(logged_out_client).dead == stale
    assert harness_run.client._state.logged_in
    assert authorization(logged_out_client) == f"Bearer {PLANTED_ACCESS_TOKEN}"
    assert session_file.read_bytes() == content


@pytest.mark.parametrize("status", [429, 503])
def test_retry_later_is_re_raised_with_the_session_and_file_unchanged(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, status: int
) -> None:
    stale = log_in(logged_out_client)
    before = session(logged_out_client)
    content = session_file.read_bytes()
    http.post(TOKEN_URL, status=status, json={"detail": "synthetic: later"})

    with pytest.raises(RetryLaterError) as excinfo:
        run_renew(logged_out_client, stale)

    assert excinfo.value.__context__ is None
    assert session(logged_out_client) == before
    assert session_file.read_bytes() == content


# Storing off: a lock of the client's own, no file lock


@pytest.fixture
def lock_names(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    taken: list[str] = []

    def recording(name: str) -> Routine[LockHandle]:
        taken.append(name)
        return (yield from core_lock(name))

    monkeypatch.setattr(renewal, "lock", recording)
    return taken


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_with_storing_off_renew_takes_the_client_s_private_lock_and_no_file_lock(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    tmp_path: Path,
    lock_names: list[str],
) -> None:
    stale = log_in(logged_out_client)
    http.post(TOKEN_URL, json=refresh_answer())

    run_renew(logged_out_client, stale)

    private = harness_run.client._state.get(SessionState).private_lock_name
    assert lock_names == [private]
    assert list(tmp_path.rglob("*")) == []
    assert session(logged_out_client).record.access_token == NEW_ACCESS_TOKEN


def test_two_clients_private_lock_names_differ(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    names_seen = {logged_out_client._state.get(SessionState).private_lock_name}
    sync_cls, async_cls = renewal_support.bound_clients(store_session=False)
    cls = sync_cls if harness_run.kind == "Client" else async_cls
    first = build_client(cls, handler=http.handle, logged_in=False)
    second = build_client(cls, handler=http.handle, logged_in=False)

    names_seen |= {c._state.get(SessionState).private_lock_name for c in (first, second)}

    assert len(names_seen) == 3


STORING_OFF_CLIENTS = 20


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_storing_off_clients_that_renewed_leave_no_lock_in_the_registry(
    kind: str, http: HttpMock
) -> None:
    # GIVEN many storing-off clients, kept alive, each of which renews once
    for _ in range(STORING_OFF_CLIENTS):
        http.post(TOKEN_URL, json=refresh_answer())
    sync_cls, async_cls = renewal_support.bound_clients(store_session=False)
    tokens = {
        "access_token": PLANTED_ACCESS_TOKEN,
        "refresh_token": PLANTED_REFRESH_TOKEN,
        "device_token": PLANTED_DEVICE_TOKEN,
    }

    # WHEN each has renewed
    if kind == "Client":
        before = set(drivers._thread_locks)
        clients = [
            build_client(sync_cls, handler=http.handle, logged_in=False)
            for _ in range(STORING_OFF_CLIENTS)
        ]
        for client in clients:
            client.login_with_tokens(**tokens)
            client.refresh_token()
        added = set(drivers._thread_locks) - before
    else:

        async def renew_each() -> set[str]:
            clients = [
                build_client(async_cls, handler=http.handle, logged_in=False)
                for _ in range(STORING_OFF_CLIENTS)
            ]
            for client in clients:
                await client.login_with_tokens(**tokens)
                await client.refresh_token()
            return set(drivers._loop_locks.get(asyncio.get_running_loop(), {}))

        added = asyncio.run(renew_each())

    # THEN every renewal ran, and the process-wide lock registry holds none of their locks
    assert len(renewal_support.refresh_posts(http.calls)) == STORING_OFF_CLIENTS
    assert added == set()


def test_with_storing_on_renew_takes_the_session_file_s_locks(
    logged_out_client: GuardedClient, http: HttpMock, lock_names: list[str]
) -> None:
    stale = log_in(logged_out_client)
    http.post(TOKEN_URL, json=refresh_answer())

    run_renew(logged_out_client, stale)

    # ``locked`` takes the file's named lock through the store, never renewal's own ``lock``.
    assert lock_names == []
