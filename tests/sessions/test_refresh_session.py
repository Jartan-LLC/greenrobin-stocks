"""``refresh_session``'s adopt rule and its no-session case, at routine level.

Each case logs the harness's client in from tokens, which sends nothing, and gives the pair
an issue time from the run's clock, then runs ``refresh_session`` through the client's driver
with ``renew`` replaced by a recording stub. Each stub call leaves the current session as one of
the adopt rule's cases leaves it, so a case reads how many ``renew`` calls the routine made,
with which record and trigger, from the stub alone. The last case reads ``refresh.py`` with ``ast``.
"""

import ast
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

import greenrobin_stocks._sessions.refresh as refresh_module
from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions import renewal
from greenrobin_stocks._sessions.errors import _FULL_LOGIN_MESSAGE
from greenrobin_stocks._sessions.refresh import refresh_session
from greenrobin_stocks._sessions.state import (
    RenewalOutcome,
    Session,
    SessionRecord,
    SessionState,
)
from tests.conftest import HttpMock
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    GuardedClient,
)
from tests.sessions.support import PLANTED_ACCESS_TOKEN, PLANTED_DEVICE_TOKEN, PLANTED_REFRESH_TOKEN

pytestmark = pytest.mark.unit

TRIGGER = "refresh_token"
# How far before the call's start an adopted pair was issued, in seconds.
EARLIER = 0.5

# What one stub call does to the client's state, as a case of the adopt rule leaves it.
Step = Callable[[ClientState], None]


@pytest.fixture
def harness_clients(tmp_path: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=tmp_path / "sessions")


def log_in(client: GuardedClient) -> SessionRecord:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    # A token login records no issue time: give the pair the clock's now, the call's start.
    state = client._state
    make_current(state, replace(current(state).record, issued_at=state.clock.now()))
    return current(state).record


def current(state: ClientState) -> Session:
    session = state.get(SessionState).current
    assert session is not None
    return session


def make_current(state: ClientState, record: SessionRecord) -> None:
    session = current(state)
    state.get(SessionState)._set_current(replace(session, record=record))


def issued(access_token: str, refresh_token: str, offset: float | None) -> Step:
    """A step that makes a new pair current, issued ``offset`` seconds after the call's start.

    ``None`` gives a pair with no issue time. The fake clock doesn't move inside the routine,
    so the clock's now is the call's start.
    """

    def step(state: ClientState) -> None:
        issued_at = None if offset is None else state.clock.now() + offset
        make_current(
            state,
            replace(
                current(state).record,
                access_token=access_token,
                refresh_token=refresh_token,
                issued_at=issued_at,
            ),
        )

    return step


def unchanged(state: ClientState) -> None:
    """A step that leaves the session as it is: a renewal another thread made counts here."""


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
        self.steps[len(self.calls) - 1](state)
        return renewal_support.outcome_left(state, stale)


def install(monkeypatch: pytest.MonkeyPatch, stub: RenewStub) -> None:
    # ``refresh_session`` renews through ``renew_then_again``, which calls ``renewal.renew``.
    monkeypatch.setattr(renewal, "renew", stub)


def run_refresh(client: GuardedClient) -> None:
    assert support.run_on(client, refresh_session) is None


# One renew when the pair current after it was issued at or after the call's start


@pytest.mark.parametrize(
    "step",
    [
        issued(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, 0.0),
        issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, 3.0),
    ],
    ids=["renewed-at-the-start", "adopted-after-the-start"],
)
def test_one_renew_when_the_current_pair_was_issued_at_or_after_the_call_s_start(
    logged_out_client: GuardedClient,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    step: Step,
) -> None:
    # GIVEN a logged-in client, and a renew that leaves a pair issued no earlier than the start
    record = log_in(logged_out_client)
    stub = RenewStub([step])
    install(monkeypatch, stub)

    # WHEN the routine runs
    run_refresh(logged_out_client)

    # THEN one renew, of the record current at the start, for the public trigger
    assert stub.calls == [(record, TRIGGER)]
    assert http.calls == []


def test_one_renew_when_the_pair_left_unchanged_was_issued_at_the_start(
    logged_out_client: GuardedClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN a pair issued at the call's start (the token login read the same, unmoved clock)
    record = log_in(logged_out_client)
    stub = RenewStub([unchanged])
    install(monkeypatch, stub)

    run_refresh(logged_out_client)

    assert stub.calls == [(record, TRIGGER)]


# A second renew, from the then-current record, when that pair is older or of no age


@pytest.mark.parametrize(
    "offset", [-EARLIER, None], ids=["issued-before-the-start", "no-issued-at"]
)
def test_a_second_renew_from_the_adopted_record_when_its_pair_is_older_than_the_start(
    logged_out_client: GuardedClient,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    offset: float | None,
) -> None:
    # GIVEN a first renew that adopts a pair issued before the start, or with no issue time
    record = log_in(logged_out_client)
    stub = RenewStub(
        [
            issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, offset),
            issued(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, 0.0),
        ]
    )
    install(monkeypatch, stub)

    # WHEN the routine runs
    run_refresh(logged_out_client)

    # THEN exactly two renews: the second from the record the first left current
    assert record.issued_at is not None
    adopted = replace(
        record,
        access_token=OTHER_ACCESS_TOKEN,
        refresh_token=OTHER_REFRESH_TOKEN,
        issued_at=None if offset is None else record.issued_at - EARLIER,
    )
    assert stub.calls == [(record, TRIGGER), (adopted, TRIGGER)]
    assert http.calls == []


def test_never_a_third_renew_even_when_the_second_leaves_an_older_pair(
    logged_out_client: GuardedClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN two renews that each leave a pair issued before the start
    log_in(logged_out_client)
    stub = RenewStub(
        [
            issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, -EARLIER),
            issued(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, -EARLIER),
        ]
    )
    install(monkeypatch, stub)

    run_refresh(logged_out_client)

    # THEN the routine stops at two
    assert len(stub.calls) == 2


# Exceptions from renew propagate as the same object, with no further renew


@pytest.mark.parametrize("fail_at", [1, 2], ids=["first-renew", "second-renew"])
def test_an_exception_from_renew_propagates_as_the_same_object(
    logged_out_client: GuardedClient, monkeypatch: pytest.MonkeyPatch, fail_at: int
) -> None:
    log_in(logged_out_client)
    stub = RenewStub([issued(OTHER_ACCESS_TOKEN, OTHER_REFRESH_TOKEN, -EARLIER)], fail_at=fail_at)
    install(monkeypatch, stub)

    with pytest.raises(RuntimeError) as excinfo:
        run_refresh(logged_out_client)

    assert excinfo.value is stub.error
    assert len(stub.calls) == fail_at


# No current session, at the start or after the first renew


def test_a_logged_in_client_with_no_session_raises_full_login_and_renews_nothing(
    client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the harness's client, marked logged in, with no session
    stub = RenewStub([])
    install(monkeypatch, stub)

    # WHEN the routine runs
    with pytest.raises(FullLoginRequiredError) as excinfo:
        run_refresh(client)

    # THEN the fixed message, no renew and nothing sent
    assert str(excinfo.value) == _FULL_LOGIN_MESSAGE
    assert stub.calls == []
    assert http.calls == []


def test_a_session_cleared_during_the_first_renew_raises_full_login_with_no_second(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN a first renew during which the session is cleared
    record = log_in(logged_out_client)
    stub = RenewStub([cleared])
    install(monkeypatch, stub)

    with pytest.raises(FullLoginRequiredError) as excinfo:
        run_refresh(logged_out_client)

    assert str(excinfo.value) == _FULL_LOGIN_MESSAGE
    assert stub.calls == [(record, TRIGGER)]
    assert http.calls == []


# refresh.py sends nothing, takes no lock and opens no file of its own


FORBIDDEN_CALLS = {"request", "locked", "lock", "load", "save", "open"}


def test_refresh_calls_no_request_lock_or_file_routine_and_imports_only_core_and_sessions() -> None:
    tree = ast.parse(Path(refresh_module.__file__).read_text(encoding="utf-8"))
    called = {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name | ast.Attribute)
    }
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }

    assert "renew_then_again" in called
    assert called & FORBIDDEN_CALLS == set()
    assert {
        module.split(".")[1] for module in imported if module.startswith("greenrobin_stocks.")
    } <= {
        "_core",
        "_sessions",
    }
