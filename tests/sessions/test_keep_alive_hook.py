"""``before_request``'s keep-alive branch, at routine level, on both clients.

Each case logs the guarded client in from a session file the test writes, issued at the run's
clock time T, then runs ``renewal.before_request`` through the client's driver with ``renew``
replaced by a recording stub. Each stub call leaves the current session as one outcome of the
real ``renew`` leaves it, so a case reads from the stub alone how many ``renew`` calls the hook
made, with which record and trigger. The fake clock doesn't move inside the routine, so the
hook's now is the clock's.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions import renewal
from greenrobin_stocks._sessions.state import (
    RenewalOutcome,
    Session,
    SessionRecord,
    SessionState,
)
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    GuardedClient,
)

pytestmark = pytest.mark.unit

AGE = 3600
# Long enough that expiry alone never renews in these cases: the age plus renewal's margin.
EXPIRES_IN = 86400
KEEP_ALIVE = "keep_alive"

# What one stub call does to the client's state, as one outcome of the real ``renew`` leaves it.
Step = Callable[[ClientState], None]


@pytest.fixture
def keep_alive_age() -> float | None:
    """The clients' keep-alive age; a case parametrizes it to turn the keep-alive off."""
    return AGE


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(
    session_dir: Path, keep_alive_age: float | None
) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir, keep_alive_age=keep_alive_age)


def log_in(
    client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    *,
    issued_at: float | None,
    expires_in: int = EXPIRES_IN,
) -> SessionRecord:
    """A stored-session login of the planted pair issued at ``issued_at``; records cleared."""
    support.write_session_file(
        session_dir / "robinhood.session.json",
        support.saved_record(issued_at=issued_at, expires_in=expires_in),
    )
    support.accept_check(http)
    client.login()
    http.reset()
    return current(client._state).record


def current(state: ClientState) -> Session:
    session = state.get(SessionState).current
    assert session is not None
    return session


def issued(access_token: str, refresh_token: str, offset: float | None) -> Step:
    """A step that makes a new pair current, issued ``offset`` seconds after the hook's now.

    ``None`` gives a pair of unknown age.
    """

    def step(state: ClientState) -> None:
        issued_at = None if offset is None else state.clock.now() + offset
        session = current(state)
        record = replace(
            session.record,
            access_token=access_token,
            refresh_token=refresh_token,
            issued_at=issued_at,
        )
        state.get(SessionState)._set_current(replace(session, record=record))

    return step


REFRESHED = issued(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, 0.0)
ADOPTED_OLD = issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, -(AGE + 1))
ADOPTED_YOUNG = issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, -(AGE - 1))
ADOPTED_UNKNOWN = issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, None)


def cleared(state: ClientState) -> None:
    """A step that leaves no current session, as a concurrent ``logout`` does."""
    state.get(SessionState)._set_current(None)


class RenewStub:
    """Stands in for ``renew``: records each call, then runs the next step on the state."""

    def __init__(self, steps: Sequence[Step], *, fail_at: int | None = None) -> None:
        self.steps = list(steps)
        self.fail_at = fail_at
        self.error = RuntimeError("synthetic: renew failed")
        self.calls: list[tuple[SessionRecord, str]] = []

    def __call__(
        self, state: ClientState, stale: SessionRecord, trigger: str
    ) -> Routine[RenewalOutcome]:
        yield from ()
        self.calls.append((stale, trigger))
        if self.fail_at == len(self.calls):
            raise self.error
        # A call past the case's steps leaves the session as it is, for the case to count.
        if len(self.calls) <= len(self.steps):
            self.steps[len(self.calls) - 1](state)
        return renewal_support.outcome_left(state, stale)


def install(monkeypatch: pytest.MonkeyPatch, stub: RenewStub) -> None:
    monkeypatch.setattr(renewal, "renew", stub)


def run_hook(client: GuardedClient) -> None:
    assert support.run_on(client, renewal.before_request) is None


# A due record: one keep-alive renew; a second only for an adopted pair still older than the age


@pytest.mark.parametrize(
    "step",
    [REFRESHED, ADOPTED_YOUNG, ADOPTED_UNKNOWN, cleared],
    ids=["refreshed", "adopted-younger-pair", "adopted-pair-of-unknown-age", "session-cleared"],
)
def test_a_due_record_gets_one_keep_alive_renew_when_what_it_leaves_is_not_due(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    step: Step,
) -> None:
    # GIVEN a session issued at T, the clock past T + A, and a renew leaving one of its outcomes
    record = log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(AGE + 1)
    stub = RenewStub([step])
    install(monkeypatch, stub)

    # WHEN the hook runs before a call
    run_hook(logged_out_client)

    # THEN one renew, of the current record, for the keep-alive trigger, and nothing sent
    assert stub.calls == [(record, KEEP_ALIVE)]
    assert http.calls == []


def test_a_pair_adopted_older_than_the_age_gets_exactly_one_more_renew(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a first renew that adopts a pair itself older than the age
    record = log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(AGE + 1)
    stub = RenewStub([ADOPTED_OLD, REFRESHED])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    # THEN exactly two renews: the second from the adopted record
    adopted = replace(
        record,
        access_token=OTHER_ACCESS_TOKEN,
        refresh_token=OTHER_REFRESH_TOKEN,
        issued_at=harness_run.clock.now() - (AGE + 1),
    )
    assert stub.calls == [(record, KEEP_ALIVE), (adopted, KEEP_ALIVE)]
    assert http.calls == []


def test_never_a_third_renew_even_when_the_second_leaves_an_old_pair(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(AGE + 1)
    stub = RenewStub([ADOPTED_OLD, issued(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, -(AGE + 5))])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    assert len(stub.calls) == 2


# Renewal's conditions come first: expired and old renews once, by expiry


def test_an_expired_record_older_than_the_age_renews_once_by_renewal_s_trigger(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a session past both its expiry and the keep-alive age
    record = log_in(
        logged_out_client, http, session_dir, issued_at=harness_run.clock.now(), expires_in=AGE
    )
    harness_run.clock.sleep(AGE + 1)
    stub = RenewStub([ADOPTED_OLD])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    # THEN one renew, by renewal's trigger, and no keep-alive renew after it
    assert stub.calls == [(record, "before_request")]


# Not due: no renew


def test_a_record_younger_than_the_age_gets_no_renew(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(AGE - 1)
    stub = RenewStub([])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    assert stub.calls == []


@pytest.mark.parametrize("keep_alive_age", [None])
def test_with_the_keep_alive_off_an_old_record_gets_no_renew(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(10 * EXPIRES_IN - 1)
    # Expiry would renew it: give it no expires_in, so only the age could.
    session = current(logged_out_client._state)
    logged_out_client._state.get(SessionState)._set_current(
        replace(session, record=replace(session.record, expires_in=None))
    )
    stub = RenewStub([])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    assert stub.calls == []


def test_a_record_of_unknown_age_is_never_handed_to_renew_by_the_keep_alive(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_in(logged_out_client, http, session_dir, issued_at=None)
    harness_run.clock.sleep(10 * EXPIRES_IN)
    stub = RenewStub([])
    install(monkeypatch, stub)

    run_hook(logged_out_client)

    assert stub.calls == []


# renew's exception propagates as the same object, with no second renew


@pytest.mark.parametrize("fail_at", [1, 2], ids=["first-renew", "second-renew"])
def test_an_exception_from_renew_propagates_as_the_same_object(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_at: int,
) -> None:
    log_in(logged_out_client, http, session_dir, issued_at=harness_run.clock.now())
    harness_run.clock.sleep(AGE + 1)
    stub = RenewStub([ADOPTED_OLD], fail_at=fail_at)
    install(monkeypatch, stub)

    with pytest.raises(RuntimeError) as excinfo:
        run_hook(logged_out_client)

    assert excinfo.value is stub.error
    assert len(stub.calls) == fail_at
