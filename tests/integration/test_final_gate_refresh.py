"""The final gate's refresh after a real 401, offline: one read sent with a broken token.

Each run logs the client in from a stored session in ``tmp_path`` (``final_gate_setup``'s
``session_dir``), so the session hook renews on a 401 as the live client's does, and chooses
the session section alone. On the owner's approval the step puts a made-up access token in
the client's session, in memory, and reads the user profile once: the mock answers that read
401, then the refresh grant, then the resent read. Every token is synthetic
(``tests.sessions``' support modules).
"""

import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks._accounts._records.urls import USER
from greenrobin_stocks._sessions import store, wire
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.refresh_check import BROKEN_ACCESS_TOKEN
from tests.integration.final_gate.run import EVERY_STEP_SKIPPED, FAILED_EXIT, run
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate_offline import (
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    non_gets,
)
from tests.integration.live_login import SETUP_MESSAGE
from tests.sessions.renewal_support import NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, refresh_answer
from tests.sessions.support import PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN

pytestmark = pytest.mark.unit

STEP = "refresh after a real 401"
APPROVE = f"{APPROVAL_WORD}\n"
SESSION_ONLY = selecting({GateSection.SESSION}, "--only")
USER_ID = "0f000001-0000-4000-8000-0000000000f1"
PROFILE = {"id": USER_ID, "username": "planted-user-qx"}
PLANTED = (
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    BROKEN_ACCESS_TOKEN,
    USER_ID,
)


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run, with the session directory its client logged in from."""

    session_dir: Path

    def current_access_token(self) -> str | None:
        current = self.setup.client._state.get(SessionState).current
        return None if current is None else current.record.access_token

    def saved_access_token(self) -> str | None:
        saved = store.decode((self.session_dir / "robinhood.session.json").read_bytes())
        return None if saved is None else saved.access_token


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    tmp_path: Path,
    typed: str = APPROVE,
    *,
    stored: bool = True,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    session_dir = tmp_path / "sessions"
    setup = setup_factory(typed, confirm=APPROVAL_WORD, session_dir=session_dir if stored else None)
    arguments = dataclasses.replace(scenario.arguments, selection=SESSION_ONLY)
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code, session_dir)


def answer_refused_then(http: HttpMock, *, refresh: object, read: object = PROFILE) -> None:
    """Answer the profile read 401, the refresh with ``refresh``, the resent read with ``read``."""
    http.get(USER, status=401, json={"detail": "planted refusal"})
    if isinstance(refresh, FinalGateRefusal):
        http.post(wire.TOKEN_URL, status=refresh.status, json=refresh.body)
    else:
        http.post(wire.TOKEN_URL, json=refresh)
    http.get(USER, json=read)


def sent(http: HttpMock) -> list[tuple[str, str, str | None]]:
    """Each profile read and token request: method, URL, and the Authorization it carried."""
    return [
        (call.request.method, str(call.request.url), call.request.headers.get("Authorization"))
        for call in http.calls
        if str(call.request.url) in {USER, wire.TOKEN_URL}
    ]


def test_a_401_to_the_broken_token_is_answered_by_one_refresh_and_the_read_is_answered(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    answer_refused_then(http, refresh=refresh_answer())

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outcome(STEP) == "renewed after the 401, pair rotated, read answered"
    broken = f"Bearer {BROKEN_ACCESS_TOKEN}"
    assert sent(http) == [
        ("GET", USER, broken),
        ("POST", wire.TOKEN_URL, None),
        ("GET", USER, f"Bearer {NEW_ACCESS_TOKEN}"),
    ]
    (token_post,) = non_gets(http)
    assert b'"grant_type":"refresh_token"' in token_post.content.replace(b" ", b"")
    assert ran.current_access_token() == NEW_ACCESS_TOKEN
    assert ran.saved_access_token() == NEW_ACCESS_TOKEN
    assert ran.code == 0
    assert [line for line in ran.outside if any(value in line for value in PLANTED)] == []


def test_the_step_comes_right_after_the_account_reads_and_shows_its_screen_first(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    answer_refused_then(http, refresh=refresh_answer())

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outside[0].startswith("account reads: ")
    assert ran.outside[1].startswith(f"{STEP}: ")
    (screen,) = ran.screens
    assert screen[0] == f"step: {STEP}"
    assert any("load_user_profile" in line for line in screen)
    assert any("401" in line for line in screen)
    assert not any(value in line for line in screen for value in PLANTED)


def test_a_refused_refresh_stops_the_run_with_the_setup_instruction(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    answer_refused_then(http, refresh=FinalGateRefusal(400, {"error": "invalid_grant"}))

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outside[-2:] == [
        f"{STEP}: refresh refused, RequestRefusedError, status 400, body keys error",
        SETUP_MESSAGE,
    ]
    assert ran.code == FAILED_EXIT
    assert [method for method, _, _ in sent(http)] == ["GET", "POST"]
    assert ran.saved_access_token() == PLANTED_ACCESS_TOKEN


def test_a_refused_refresh_names_its_body_keys_and_no_value(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    planted = "PLANTED-grant-reason-qv"
    answer_refused_then(http, refresh=FinalGateRefusal(401, {"detail": planted, "code": planted}))

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert (
        ran.outcome(STEP)
        == "refresh refused, RequestRefusedError, status 401, body keys detail, code"
    )
    assert planted not in ran.setup.stdout.getvalue()


def test_a_refresh_answered_without_both_tokens_is_refused_with_no_cause(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    # GIVEN the refresh answered 200 with an access token and no refresh token
    answer_refused_then(http, refresh={"access_token": NEW_ACCESS_TOKEN, "token_type": "Bearer"})

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outside[-2:] == [f"{STEP}: refresh refused, no cause", SETUP_MESSAGE]
    assert ran.code == FAILED_EXIT


def test_a_declined_screen_sends_nothing_and_leaves_the_token(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, tmp_path, "no\n")

    assert ran.outcome(STEP) == "declined"
    assert sent(http) == []
    assert ran.current_access_token() == PLANTED_ACCESS_TOKEN
    assert ran.code == 0


def test_without_a_stored_session_the_step_is_skipped_with_no_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, tmp_path, stored=False)

    assert ran.outcome(STEP) == "skipped, no stored session to renew"
    assert ran.screens == []
    assert sent(http) == []
    assert ran.outside[-1] == (
        f"{EVERY_STEP_SKIPPED}session: {STEP}: skipped, no stored session to renew"
    )
    assert ran.code == FAILED_EXIT


def test_a_read_answered_without_a_401_fails_the_step_and_puts_the_token_back(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    http.get(USER, json=PROFILE)

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outcome(STEP) == "read answered with the broken token, no renewal"
    assert ran.outside[-1] == f"failed: {STEP}"
    assert ran.current_access_token() == PLANTED_ACCESS_TOKEN
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


def test_a_read_that_fails_otherwise_fails_the_step_and_puts_the_token_back(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> None:
    http.get(USER, status=500, json={"detail": "planted"})

    ran = start(final_gate_setup, final_gate_scenario, tmp_path)

    assert ran.outcome(STEP) == "failed, RequestRefusedError, status 500"
    assert ran.outside[-1] == f"failed: {STEP}"
    assert ran.current_access_token() == PLANTED_ACCESS_TOKEN
    assert ran.code == FAILED_EXIT
