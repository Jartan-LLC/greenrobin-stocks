"""What ``renew`` returns for each case its docstring lists, and how its callers decide from it.

The ``renew`` cases log the harness's client in from tokens (``login_with_tokens``, which
sends nothing and, storing on, saves the file), then run ``renew`` itself through the client's
driver, on both clients. A logout meanwhile is ``login.end_login``, the body of ``logout``,
run from a seam the renewal passes under its lock: the refresh request, the file read or the
file write. The caller cases replace ``renewal.renew`` with a stub returning a chosen outcome.
Every token is synthetic (``support``, ``renewal_support``).
"""

import errno
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    LoginRequiredError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions import login, renewal
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.refresh import refresh_session
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import (
    ConnectionFailed,
    OutcomeKind,
    RenewalHold,
    RenewalOutcome,
    Session,
    SessionState,
    Trigger,
)
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun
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
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    token_answer,
)

pytestmark = pytest.mark.unit

OTHER = pair_record(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN)


@pytest.fixture
def session_file(tmp_path: Path) -> Path:
    return tmp_path / "sessions" / "robinhood.session.json"


@pytest.fixture
def store_session() -> bool:
    """Whether the clients store their session; a case parametrizes it to turn storing off."""
    return True


@pytest.fixture
def harness_clients(
    session_file: Path, store_session: bool
) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(
        session_path=session_file.parent, store_session=store_session
    )


def log_in(client: GuardedClient) -> SessionRecord:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    return current(client).record


def current(client: GuardedClient) -> Session:
    session = client._state.get(SessionState).current
    assert session is not None
    return session


def run_renew(
    client: GuardedClient, stale: SessionRecord, trigger: Trigger = Trigger.REFRESH_TOKEN
) -> RenewalOutcome:
    return support.run_on(client, lambda state: renew(state, stale, trigger))


def logout_first(
    state: ClientState, run: Callable[..., Routine[Any]]
) -> Callable[..., Routine[Any]]:
    """Wrap a routine the renewal runs under its lock so the client logs out just before it."""

    def wrapped(*args: Any, **kwargs: Any) -> Routine[Any]:
        login.end_login(state)
        return (yield from run(*args, **kwargs))

    return wrapped


# ROTATED: Robinhood rotated the pair, which is the client's session on return


@pytest.mark.parametrize("store_session", [True, False], ids=["storing", "storing-off"])
def test_a_refresh_returns_rotated_with_the_renewed_session(
    logged_out_client: GuardedClient, http: HttpMock, store_session: bool
) -> None:
    stale = log_in(logged_out_client)
    http.post(TOKEN_URL, json=refresh_answer())

    outcome = run_renew(logged_out_client, stale)

    assert outcome.kind is OutcomeKind.ROTATED
    session = current(logged_out_client)
    assert outcome.session is session
    assert (session.record.access_token, session.record.refresh_token) == (
        NEW_ACCESS_TOKEN,
        NEW_REFRESH_TOKEN,
    )
    # Saved, the new pair is the synced one; storing off, there is none.
    assert session.synced == (session.record if store_session else None)


def test_a_refresh_whose_save_fails_still_returns_rotated_keeping_the_synced_pair(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = log_in(logged_out_client)
    http.post(TOKEN_URL, json=refresh_answer())

    def unwritable(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "synthetic: disk full")

    monkeypatch.setattr("greenrobin_stocks._sessions.store.write_private", unwritable)

    outcome = run_renew(logged_out_client, stale)

    assert outcome.kind is OutcomeKind.ROTATED
    session = current(logged_out_client)
    assert outcome.session is session
    assert session.record.access_token == NEW_ACCESS_TOKEN
    assert session.synced == stale


# ADOPTED: the pair another sharer saved in the file, with nothing sent


def test_a_sharer_s_pair_in_the_file_returns_adopted_with_that_pair_and_no_request(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    stale = log_in(logged_out_client)
    support.write_session_file(session_file, OTHER)

    outcome = run_renew(logged_out_client, stale)

    assert outcome.kind is OutcomeKind.ADOPTED
    session = current(logged_out_client)
    assert outcome.session is session
    assert session.record == OTHER
    assert http.calls == []


# SUPERSEDED: the session renew was given is no longer the client's


def test_a_pair_another_user_renewed_returns_superseded_with_the_current_session(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    log_in(logged_out_client)
    before = current(logged_out_client)

    outcome = run_renew(logged_out_client, OTHER)

    assert outcome == RenewalOutcome(OutcomeKind.SUPERSEDED, before)
    assert http.calls == []


def test_a_client_with_no_session_returns_superseded_with_none(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    outcome = run_renew(logged_out_client, OTHER)

    assert outcome == RenewalOutcome(OutcomeKind.SUPERSEDED, None)
    assert http.calls == []


@pytest.mark.parametrize(
    "seam",
    [
        (renewal, "request"),
        (renewal, "load"),
        (renewal, "save"),
    ],
    ids=["during-the-refresh", "during-the-file-read", "during-the-save"],
)
def test_a_logout_under_the_lock_returns_superseded_with_none(
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    seam: tuple[object, str],
) -> None:
    # GIVEN a renewal that would adopt (a sharer's pair in the file) or rotate (a refresh
    # Robinhood accepts), and a logout just before the seam named
    stale = log_in(logged_out_client)
    module, name = seam
    if name == "load":
        support.write_session_file(session_file, OTHER)
    http.post(TOKEN_URL, json=refresh_answer())
    monkeypatch.setattr(module, name, logout_first(logged_out_client._state, getattr(module, name)))

    outcome = run_renew(logged_out_client, stale)

    # THEN it reports that the session it was given is gone, and the client holds none
    assert outcome == RenewalOutcome(OutcomeKind.SUPERSEDED, None)
    assert logged_out_client._state.get(SessionState).current is None


# HELD_OFF: the keep-alive's renewal held off, nothing sent


def test_a_held_keep_alive_returns_held_off_with_the_stale_session_and_no_request(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    stale = log_in(logged_out_client)
    sessions = logged_out_client._state.get(SessionState)
    # A connection-failure hold, which holds off only the keep-alive.
    sessions.hold_renewal(RenewalHold(stale, harness_run.clock.now() + 60, ConnectionFailed()))
    before = current(logged_out_client)

    outcome = run_renew(logged_out_client, stale, Trigger.KEEP_ALIVE)

    assert outcome == RenewalOutcome(OutcomeKind.HELD_OFF, before)
    assert http.calls == []


# login's refused point logs in from a renewed or adopted pair, else runs the full login


@pytest.mark.parametrize(
    ("kind", "full_login"),
    [
        (OutcomeKind.ROTATED, False),
        (OutcomeKind.ADOPTED, False),
        (OutcomeKind.SUPERSEDED, True),
        (OutcomeKind.HELD_OFF, True),
    ],
    ids=["rotated", "adopted", "superseded", "held-off"],
)
def test_the_refused_point_decides_from_the_outcome_renew_returns(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: OutcomeKind,
    full_login: bool,
) -> None:
    # GIVEN a stored session with no access token, which goes straight to the refused point,
    # and a renew returning ``kind`` with the session it was given
    support.refuse_prompts(monkeypatch)
    support.write_session_file(
        session_file, support.saved_record(access_token=None, username=USERNAME)
    )
    http.post(TOKEN_URL, json=token_answer(access_token=NEW_ACCESS_TOKEN))

    def stub(state: ClientState, stale: SessionRecord, trigger: str) -> Routine[RenewalOutcome]:
        yield from ()
        return RenewalOutcome(kind, state.get(SessionState).current)

    monkeypatch.setattr(renewal, "renew", stub)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN a renewed or adopted pair logs it in from the stored session, sending nothing;
    # any other outcome runs the full login with the file's device token
    state = logged_out_client.get_login_state()
    if full_login:
        assert state.kind is LoginKind.FULL
        assert [sent(call)[2]["device_token"] for call in http.calls] == [PLANTED_DEVICE_TOKEN]
    else:
        assert state.kind is LoginKind.STORED_SESSION
        assert http.calls == []


# The public refresh raises when the renewal leaves no session, after either renewal


@pytest.mark.parametrize("cleared_at", [1, 2], ids=["first-renewal", "second-renewal"])
def test_the_refresh_raises_login_required_when_a_renewal_leaves_no_session(
    logged_out_client: GuardedClient, monkeypatch: pytest.MonkeyPatch, cleared_at: int
) -> None:
    # GIVEN a first renewal that adopts a pair older than the call (so a second follows), and
    # a logout during renewal ``cleared_at``
    log_in(logged_out_client)
    calls: list[SessionRecord] = []

    def stub(state: ClientState, stale: SessionRecord, trigger: str) -> Routine[RenewalOutcome]:
        yield from ()
        calls.append(stale)
        sessions = state.get(SessionState)
        if len(calls) == cleared_at:
            login.end_login(state)
            return RenewalOutcome(OutcomeKind.SUPERSEDED, None)
        session = sessions.current
        assert session is not None
        older = replace(session, record=replace(OTHER, issued_at=state.clock.now() - 1))
        sessions._set_current(older)
        return RenewalOutcome(OutcomeKind.ADOPTED, older)

    monkeypatch.setattr(renewal, "renew", stub)

    # WHEN the public refresh runs, THEN it raises, after as many renewals as ran
    with pytest.raises(LoginRequiredError) as excinfo:
        support.run_on(logged_out_client, refresh_session)
    assert type(excinfo.value) is LoginRequiredError
    assert len(calls) == cleared_at
