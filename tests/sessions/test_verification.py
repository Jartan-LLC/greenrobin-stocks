"""The login's verification flow: workflow start, challenge, app approval, SMS, completion.

Each case runs ``run_verification`` on both clients through the harness, logged out, on
the suite mock and the run's fake clock, so no wait sleeps; ``input`` is answered by the
test. Every id, token and code is synthetic (``support``).
"""

import ast
import asyncio
import logging
import math
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    GreenrobinStocksError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine, run_async
from greenrobin_stocks._sessions import login, verification, wire
from greenrobin_stocks._sessions.errors import VerificationTimeoutError
from greenrobin_stocks._sessions.verification import run_verification
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun, build_client
from tests.request.leak_check import leak_check
from tests.sessions import support
from tests.sessions.support import (
    APPROVED,
    INQUIRIES_URL,
    MACHINE_URL,
    OTHER_SMS_CODE,
    PENDING,
    PLANTED_DEVICE_TOKEN,
    PLANTED_SMS_CODE,
    PROMPT_STATUS_URL,
    SMS_CHALLENGE_ID,
    SMS_RESPOND_URL,
    WORKFLOW_ID,
    YieldingClock,
    challenge_answer,
    code_answer,
    machine_answer,
    prompt_status,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

LOGGER = "greenrobin_stocks._sessions.verification"
SESSIONS = Path(verification.__file__).parent
# What each step's timeout message says ran out.
STEP_WORDS = {
    "challenge read": "no verification challenge came to answer",
    "app approval": (
        "the login wasn't approved in the Robinhood app in time, and no SMS code was offered "
        "in its place"
    ),
    "verification code": "no verification code was accepted in time",
    "workflow completion": "Robinhood didn't mark the verification approved in time",
    "re-login": "Robinhood was still processing the verification at the last login try",
}


def verify(client: Client) -> None:
    """Run the verification of the planted device token and workflow on ``client``."""

    def make(state: ClientState) -> Routine[None]:
        return run_verification(state, device_token=PLANTED_DEVICE_TOKEN, workflow_id=WORKFLOW_ID)

    support.run_on(client, make)


def calls_to(http: HttpMock, method: str, url: str) -> list[Any]:
    """The recorded requests of ``method`` to ``url``, in order, decoded."""
    return [
        sent(call)
        for call in http.calls
        if call.request.method == method and str(call.request.url) == url
    ]


def last_call(http: HttpMock) -> tuple[str, str]:
    """The method and URL of the last recorded request."""
    request = http.calls[-1].request
    return request.method, str(request.url)


def register_prompt(http: HttpMock) -> None:
    """Workflow start and a challenge read giving an app prompt."""
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer("prompt", "issued"))


def register_approval(http: HttpMock, *statuses: str) -> None:
    """An app prompt whose status answers ``statuses`` in turn, the last repeating."""
    register_prompt(http)
    for status in statuses:
        http.get(PROMPT_STATUS_URL, json=prompt_status(status))


def register_sms_challenge(http: HttpMock, challenge_type: str = "sms") -> None:
    """Workflow start and a challenge read giving an issued SMS or email challenge."""
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer(challenge_type, "issued", SMS_CHALLENGE_ID))


def answer_codes(monkeypatch: pytest.MonkeyPatch, *codes: str) -> list[str]:
    """Answer each ``input`` prompt with the next code; return the prompts asked."""
    prompts: list[str] = []
    remaining = list(codes)

    def fake_input(prompt: str = "") -> str:
        prompts.append(prompt)
        return remaining.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)
    return prompts


def records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == LOGGER]


# Approval stops at the first "validated", then completion


def test_approval_stops_polling_at_the_first_validated_answer(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
) -> None:
    # GIVEN an app prompt answering "not yet" twice, then "validated" (which would repeat)
    register_approval(http, "issued", "issued", "validated")
    http.post(INQUIRIES_URL, json=APPROVED)

    verify(logged_out_client)

    # THEN three status reads, the completion POST after them, and nothing more
    assert len(calls_to(http, "GET", PROMPT_STATUS_URL)) == 3
    assert [sent(call) for call in http.calls] == [
        ("POST", MACHINE_URL, wire.machine_body(PLANTED_DEVICE_TOKEN, WORKFLOW_ID)),
        ("GET", INQUIRIES_URL, None),
        ("GET", PROMPT_STATUS_URL, None),
        ("GET", PROMPT_STATUS_URL, None),
        ("GET", PROMPT_STATUS_URL, None),
        ("POST", INQUIRIES_URL, wire.COMPLETION_BODY),
    ]
    assert harness_run.clock.waits == [5, 15, 15, 15]


# The approval-success record once, nothing after it about waiting


def test_approval_success_is_recorded_once_and_no_wait_record_follows(
    logged_out_client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    register_approval(http, "issued", "issued", "validated")
    http.post(INQUIRIES_URL, json=APPROVED)
    caplog.set_level(logging.DEBUG)

    verify(logged_out_client)

    seen = records(caplog)
    successes = [i for i, r in enumerate(seen) if r.getMessage() == verification.APPROVED]
    assert len(successes) == 1
    assert seen[successes[0]].levelno == logging.INFO
    assert not [r for r in seen[successes[0] + 1 :] if "wait" in r.getMessage().lower()]
    asks = [r for r in seen if r.msg == verification.APPROVE_IN_APP]
    assert len(asks) == 1
    assert asks[0].levelno == logging.WARNING


# No approval within 120 s switches to SMS, which has its own 60 s


def test_no_approval_in_120_s_sends_the_fallback_and_answers_by_sms(
    harness_run: HarnessRun,
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN an app prompt never approved, and a fallback answered with an SMS challenge
    register_approval(http, "issued")
    http.post(INQUIRIES_URL, json=challenge_answer("sms", "issued", SMS_CHALLENGE_ID))
    http.post(INQUIRIES_URL, json={})
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    answer_codes(monkeypatch, PLANTED_SMS_CODE)

    verify(logged_out_client)

    # THEN eight status reads 15 s apart, the fallback right at 120 s after the first prompt
    # read (no wait between), then the code and one continue
    waits = harness_run.clock.waits
    assert waits == [5] + [15] * 8
    assert len(calls_to(http, "GET", PROMPT_STATUS_URL)) == 8
    assert [sent(call) for call in http.calls[10:]] == [
        ("POST", INQUIRIES_URL, wire.FALLBACK_BODY),
        ("POST", SMS_RESPOND_URL, {"response": PLANTED_SMS_CODE}),
        ("POST", INQUIRIES_URL, wire.FINALIZE_BODY),
    ]


@pytest.mark.parametrize(
    "fallback",
    [{}, challenge_answer("prompt", "issued"), {"context": {}}],
    ids=["empty", "still-a-prompt", "no-challenge"],
)
def test_a_fallback_without_an_sms_challenge_raises_naming_the_approval_step(
    logged_out_client: Client, http: HttpMock, fallback: dict[str, Any]
) -> None:
    register_approval(http, "issued")
    http.post(INQUIRIES_URL, json=fallback)

    with pytest.raises(VerificationTimeoutError) as excinfo:
        verify(logged_out_client)

    assert excinfo.value.step == "app approval"
    assert str(excinfo.value) == (
        f"the login's verification timed out: {STEP_WORDS['app approval']}; log in again to "
        "start a new one"
    )
    assert last_call(http) == ("POST", INQUIRIES_URL)


# Completion "pending" then "approved" within 120 s


def test_completion_pending_then_approved_continues(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
) -> None:
    register_approval(http, "validated")
    http.post(INQUIRIES_URL, json=PENDING)
    http.post(INQUIRIES_URL, json=PENDING)
    http.post(INQUIRIES_URL, json=APPROVED)

    verify(logged_out_client)

    assert (
        calls_to(http, "POST", INQUIRIES_URL) == [("POST", INQUIRIES_URL, wire.COMPLETION_BODY)] * 3
    )
    assert harness_run.clock.waits == [5, 15, 5, 5]


def test_completion_read_from_the_workflow_status_also_continues(
    logged_out_client: Client, http: HttpMock
) -> None:
    register_approval(http, "validated")
    http.post(
        INQUIRIES_URL,
        json={"verification_workflow": {"workflow_status": "workflow_status_approved"}},
    )

    verify(logged_out_client)

    assert len(calls_to(http, "POST", INQUIRIES_URL)) == 1


def test_a_validated_challenge_read_goes_straight_to_completion(
    logged_out_client: Client, http: HttpMock
) -> None:
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer("prompt", "validated"))
    http.post(INQUIRIES_URL, json=APPROVED)

    verify(logged_out_client)

    assert not calls_to(http, "GET", PROMPT_STATUS_URL)
    assert last_call(http) == ("POST", INQUIRIES_URL)


# Each wait running out raises naming its step


def _challenge_never_comes(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> None:
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json={"context": {}})


def _sms_code_rejected_too_late(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> None:
    register_sms_challenge(http)
    http.post(SMS_RESPOND_URL, status=400, json={"detail": "synthetic invalid code"})
    answer_codes(monkeypatch, PLANTED_SMS_CODE)


def _completion_never_approved(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> None:
    register_approval(http, "validated")
    http.post(INQUIRIES_URL, json=PENDING)


Setup = Callable[[HttpMock, pytest.MonkeyPatch], None]
TIMEOUTS: list[tuple[Setup, str, tuple[str, str], int]] = [
    (_challenge_never_comes, "challenge read", ("GET", INQUIRIES_URL), 12),
    (_sms_code_rejected_too_late, "verification code", ("POST", SMS_RESPOND_URL), 1),
    (_completion_never_approved, "workflow completion", ("POST", INQUIRIES_URL), 24),
]


@pytest.mark.parametrize(
    ("setup", "step", "last", "count"), TIMEOUTS, ids=["challenge", "sms", "completion"]
)
def test_a_wait_running_out_raises_naming_its_step_unchained_and_sends_nothing_more(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    setup: Setup,
    step: str,
    last: tuple[str, str],
    count: int,
) -> None:
    setup(http, monkeypatch)
    if step == "verification code":
        # The code is entered after the SMS step's 60 s have passed.
        clock = harness_run.clock
        answer = PLANTED_SMS_CODE

        def late_input(prompt: str = "") -> str:
            clock.sleep(61)
            return answer

        monkeypatch.setattr("builtins.input", late_input)

    with pytest.raises(VerificationTimeoutError) as excinfo:
        verify(logged_out_client)

    error = excinfo.value
    assert isinstance(error, GreenrobinStocksError)
    assert error.step == step
    assert str(error) == (
        f"the login's verification timed out: {STEP_WORDS[step]}; log in again to start a new one"
    )
    assert error.__cause__ is None
    assert error.__context__ is None
    assert last_call(http) == last
    assert len(calls_to(http, *last)) == count


def test_each_step_the_login_raises_with_is_said_in_words() -> None:
    steps = {
        verification.CHALLENGE_STEP,
        verification.APPROVAL_STEP,
        verification.CODE_STEP,
        verification.COMPLETION_STEP,
        login.RELOGIN_STEP,
    }

    assert steps == set(STEP_WORDS)
    for step in steps:
        assert str(VerificationTimeoutError(step)) == (
            f"the login's verification timed out: {STEP_WORDS[step]}; log in again to start a "
            "new one"
        )


def test_a_step_without_words_is_named() -> None:
    assert str(VerificationTimeoutError("synthetic")) == (
        "the login's verification timed out: the synthetic step ran out of time; log in again "
        "to start a new one"
    )


def test_the_challenge_read_and_completion_waits_last_60_s_and_120_s(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
) -> None:
    register_approval(http, "validated")
    http.post(INQUIRIES_URL, json=PENDING)

    with pytest.raises(VerificationTimeoutError):
        verify(logged_out_client)

    # challenge read (5), one approval pause (15), then completion pauses up to 120 s
    assert harness_run.clock.waits == [5, 15] + [5] * 24


# An SMS challenge: the code is sent, then one continue


@pytest.mark.parametrize("challenge_type", ["sms", "email"])
def test_an_sms_challenge_sends_the_code_then_one_continue(
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    challenge_type: str,
) -> None:
    register_sms_challenge(http, challenge_type)
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})
    prompts = answer_codes(monkeypatch, PLANTED_SMS_CODE)

    verify(logged_out_client)

    assert len(prompts) == 1
    assert challenge_type in prompts[0]
    assert PLANTED_SMS_CODE not in prompts[0]
    assert [sent(call) for call in http.calls[2:]] == [
        ("POST", SMS_RESPOND_URL, {"response": PLANTED_SMS_CODE}),
        ("POST", INQUIRIES_URL, wire.FINALIZE_BODY),
    ]


# A rejected code warns and asks again while the 60 s last


@pytest.mark.parametrize(
    "rejection",
    [
        {"status": 400, "json": {"detail": "synthetic invalid code"}},
        {"json": code_answer("failed")},
    ],
    ids=["400", "2xx-not-validated"],
)
def test_a_rejected_code_warns_and_asks_again(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameter
    harness_run: HarnessRun,
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    rejection: dict[str, Any],
) -> None:
    register_sms_challenge(http)
    http.post(SMS_RESPOND_URL, **rejection)
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})
    prompts = answer_codes(monkeypatch, OTHER_SMS_CODE, PLANTED_SMS_CODE)
    caplog.set_level(logging.DEBUG)

    verify(logged_out_client)

    assert len(prompts) == 2
    assert calls_to(http, "POST", SMS_RESPOND_URL) == [
        ("POST", SMS_RESPOND_URL, {"response": OTHER_SMS_CODE}),
        ("POST", SMS_RESPOND_URL, {"response": PLANTED_SMS_CODE}),
    ]
    rejected = [r for r in records(caplog) if r.msg == verification.CODE_REJECTED]
    assert [r.levelno for r in rejected] == [logging.WARNING]
    assert last_call(http) == ("POST", INQUIRIES_URL)


def test_a_rejected_code_within_60_s_asks_again_after_time_has_passed(
    harness_run: HarnessRun,
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a first code entered 59 s into the SMS step and rejected
    register_sms_challenge(http)
    http.post(SMS_RESPOND_URL, json=code_answer("failed"))
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})
    clock = harness_run.clock
    codes = [OTHER_SMS_CODE, PLANTED_SMS_CODE]

    def slow_input(prompt: str = "") -> str:
        if len(codes) == 2:
            clock.sleep(59)
        return codes.pop(0)

    monkeypatch.setattr("builtins.input", slow_input)

    verify(logged_out_client)

    assert not codes
    assert last_call(http) == ("POST", INQUIRIES_URL)


# The AsyncClient's loop runs during the waits and the SMS prompt


def test_the_event_loop_runs_during_the_waits(http: HttpMock) -> None:
    register_approval(http, "issued", "issued", "validated")
    http.post(INQUIRIES_URL, json=PENDING)
    http.post(INQUIRIES_URL, json=APPROVED)
    clock = YieldingClock()
    client = build_client(AsyncClient, handler=http.handle, logged_in=False, clock=clock)
    start = clock.now()
    seen: list[float] = []

    async def main() -> float:
        done = asyncio.Event()

        async def beside() -> None:
            while not done.is_set():
                seen.append(clock.now())
                await asyncio.sleep(0)

        task = asyncio.create_task(beside())
        await run_async(
            client._state,
            run_verification(
                client._state, device_token=PLANTED_DEVICE_TOKEN, workflow_id=WORKFLOW_ID
            ),
        )
        end = clock.now()
        done.set()
        await task
        await client.close()
        return end

    end = asyncio.run(main())

    # The coroutine beside ran at several points between the first wait and the end.
    assert len({moment for moment in seen if start < moment < end}) >= 4


def test_the_event_loop_runs_during_the_sms_prompt(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_sms_challenge(http)
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})
    asked = threading.Event()
    released = threading.Event()
    outcome: list[bool] = []

    def blocking_input(prompt: str = "") -> str:
        asked.set()
        outcome.append(released.wait(timeout=5))
        return PLANTED_SMS_CODE

    monkeypatch.setattr("builtins.input", blocking_input)
    client = build_client(AsyncClient, handler=http.handle, logged_in=False, clock=YieldingClock())

    async def main() -> None:
        async def release() -> None:
            # Off the loop, so this coroutine is resumed only if the loop runs.
            await asyncio.to_thread(asked.wait, 5)
            released.set()

        task = asyncio.create_task(release())
        await run_async(
            client._state,
            run_verification(
                client._state, device_token=PLANTED_DEVICE_TOKEN, workflow_id=WORKFLOW_ID
            ),
        )
        await task
        await client.close()

    asyncio.run(asyncio.wait_for(main(), timeout=10))

    assert outcome == [True]


# The request path carries every request


def test_every_request_carries_the_library_user_agent_and_a_finite_timeout(
    logged_out_client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_approval(http, "issued")
    http.post(INQUIRIES_URL, json=challenge_answer("sms", "issued", SMS_CHALLENGE_ID))
    http.post(INQUIRIES_URL, json={})
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    answer_codes(monkeypatch, PLANTED_SMS_CODE)

    verify(logged_out_client)

    assert len(http.calls) == 13
    for call in http.calls:
        assert call.request.headers["User-Agent"].startswith("greenrobin-stocks")
        timeouts = call.request.extensions["timeout"]
        assert timeouts
        assert all(value is not None and math.isfinite(value) for value in timeouts.values())


def test_a_429_approval_poll_is_retried_by_the_request_path(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
) -> None:
    register_prompt(http)
    http.get(PROMPT_STATUS_URL, status=429, json={}, headers={"Retry-After": "2"})
    http.get(PROMPT_STATUS_URL, json=prompt_status("validated"))
    http.post(INQUIRIES_URL, json=APPROVED)

    verify(logged_out_client)

    assert len(calls_to(http, "GET", PROMPT_STATUS_URL)) == 2
    assert harness_run.clock.waits == [5, 15, 2]
    assert last_call(http) == ("POST", INQUIRIES_URL)


def _retry_literals(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Constant):
            continue
        value: object = node.value
        if (isinstance(value, int) and value in {429, 503}) or (
            isinstance(value, str) and "retry-after" in value.lower()
        ):
            found.append(f"{path.name}:{node.lineno}: {value!r}")
    return found


def test_the_sessions_slot_holds_no_429_503_or_retry_after_literal() -> None:
    files = sorted(SESSIONS.rglob("*.py"))
    assert verification.__file__ in {str(f) for f in files}

    assert [hit for path in files for hit in _retry_literals(path)] == []


def test_the_literal_scan_finds_a_planted_retry_branch(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text('if status == 429:\n    wait(headers["Retry-After"])\n', encoding="utf-8")

    assert len(_retry_literals(sample)) == 2


# A poll failure propagates as the request path raised it


@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ],
    ids=["500", "timeout", "transport"],
)
def test_a_failed_poll_propagates_and_nothing_more_is_sent(
    logged_out_client: Client,
    http: HttpMock,
    reply: dict[str, Any],
    raised: type[Exception],
) -> None:
    register_prompt(http)
    http.get(PROMPT_STATUS_URL, **reply)

    with pytest.raises(raised) as excinfo:
        verify(logged_out_client)

    assert type(excinfo.value) is raised
    assert len(calls_to(http, "GET", PROMPT_STATUS_URL)) == 1
    assert last_call(http) == ("GET", PROMPT_STATUS_URL)


def test_a_failed_workflow_start_propagates(logged_out_client: Client, http: HttpMock) -> None:
    http.post(MACHINE_URL, status=400, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as excinfo:
        verify(logged_out_client)

    assert excinfo.value.status == 400
    assert len(http.calls) == 1


# Malformed answers raise UnexpectedResponseError naming what is wrong, with no body


def test_an_unknown_challenge_type_raises_naming_it(
    logged_out_client: Client, http: HttpMock
) -> None:
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer("synthetic-kind", "issued"))

    with pytest.raises(UnexpectedResponseError) as excinfo:
        verify(logged_out_client)

    error = excinfo.value
    assert "synthetic-kind" in str(error)
    assert error.body is None
    assert error.status == 200
    assert (error.method, error.url) == (
        "GET",
        "https://api.robinhood.com/pathfinder/inquiries/{id}/user_view/",
    )
    assert error.__context__ is None
    assert last_call(http) == ("GET", INQUIRIES_URL)


@pytest.mark.parametrize(
    "answer", [{}, {"id": ""}, {"id": 7}, ["synthetic"]], ids=["absent", "empty", "int", "list"]
)
def test_a_workflow_start_without_an_id_raises_naming_the_field(
    logged_out_client: Client, http: HttpMock, answer: Any
) -> None:
    http.post(MACHINE_URL, status=201, json=answer)

    with pytest.raises(UnexpectedResponseError) as excinfo:
        verify(logged_out_client)

    error = excinfo.value
    assert str(error) == (
        f"unexpected answer: POST {MACHINE_URL}, status 201: the answer has no machine id; "
        f"{ANSWER_CLAUSE}"
    )
    assert error.body is None
    assert error.__context__ is None
    assert len(http.calls) == 1


# No planted value in a record or a message


def test_the_approval_path_leaks_nothing(logged_out_client: Client, http: HttpMock) -> None:
    register_approval(http, "issued", "validated")
    http.post(INQUIRIES_URL, json=APPROVED)

    with leak_check(PLANTED_DEVICE_TOKEN, PLANTED_SMS_CODE) as check:
        verify(logged_out_client)

    assert any(r.name == LOGGER for r in check.records)


def test_the_sms_path_leaks_nothing(
    logged_out_client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_sms_challenge(http)
    http.post(SMS_RESPOND_URL, status=400, json={"detail": "synthetic invalid code"})
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})
    answer_codes(monkeypatch, PLANTED_SMS_CODE, PLANTED_SMS_CODE)

    with leak_check(PLANTED_DEVICE_TOKEN, PLANTED_SMS_CODE) as check:
        verify(logged_out_client)

    assert [r for r in check.records if r.msg == verification.CODE_REJECTED]


@pytest.mark.parametrize(
    ("setup", "step", "last", "count"), TIMEOUTS, ids=["challenge", "sms", "completion"]
)
def test_each_timeout_leaks_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    logged_out_client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    setup: Setup,
    step: str,
    last: tuple[str, str],
    count: int,
) -> None:
    setup(http, monkeypatch)
    clock = harness_run.clock

    def late_input(prompt: str = "") -> str:
        clock.sleep(61)
        return PLANTED_SMS_CODE

    monkeypatch.setattr("builtins.input", late_input)

    with (
        pytest.raises(VerificationTimeoutError),
        leak_check(PLANTED_DEVICE_TOKEN, PLANTED_SMS_CODE),
    ):
        verify(logged_out_client)

    assert last_call(http) == last
    assert len(calls_to(http, *last)) == count


def test_the_leak_check_would_see_a_planted_code_in_a_record() -> None:
    with pytest.raises(AssertionError, match=PLANTED_SMS_CODE), leak_check(PLANTED_SMS_CODE):
        logging.getLogger(LOGGER).warning("code %s", PLANTED_SMS_CODE)
