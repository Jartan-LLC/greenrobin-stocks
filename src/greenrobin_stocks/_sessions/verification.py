"""The verification Robinhood asks for after a login: app approval, or a code by SMS or email.

``run_verification`` carries one workflow through, one routine per step: start the
workflow's machine, read its challenge, then either wait for the app approval (switching to
SMS when it doesn't come) or answer a code, and wait for the workflow to complete. Each wait
is measured on the client's clock from its own step's start, and every pause is the wait
effect, so ``AsyncClient`` never blocks its loop. The approval wait returns on the first
validated answer and nothing polls the approval after it.

Every request goes through the request path, unhooked, which retries what it retries; a
request that fails ends the verification with the request path's exception. Records go to
this module's logger; the authentication guide's "Log records" section
(``docs/authentication.md``) lists them.
"""

import logging
from dataclasses import dataclass
from typing import Final

from greenrobin_stocks._core import ClientState, Routine, blocking, wait
from greenrobin_stocks._request import JSONValue, RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.values import Method
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.errors import VerificationTimeoutError
from greenrobin_stocks._sessions.record import text

logger = logging.getLogger(__name__)

# Each step's pause between requests and its wait, in seconds: the lengths 3.4.16 used, since
# Robinhood documents none for its verification workflow and these are known to work.
CHALLENGE_POLL_SECONDS: Final = 5.0
CHALLENGE_READ_SECONDS: Final = 60.0
APPROVAL_POLL_SECONDS: Final = 15.0
APPROVAL_SECONDS: Final = 120.0
CODE_SECONDS: Final = 60.0
COMPLETION_POLL_SECONDS: Final = 5.0
COMPLETION_SECONDS: Final = 120.0

# The step each VerificationTimeoutError names.
CHALLENGE_STEP: Final = "challenge read"
APPROVAL_STEP: Final = "app approval"
CODE_STEP: Final = "verification code"
COMPLETION_STEP: Final = "workflow completion"

APPROVE_IN_APP: Final = "Approve this login in the Robinhood app: waiting up to %g s"
APPROVED: Final = "App approval succeeded"
SWITCHING_TO_SMS: Final = "No app approval within %g s: switching the verification to SMS"
CODE_REJECTED: Final = "Robinhood rejected the %s verification code"

PROMPT: Final = "prompt"
SMS: Final = "sms"
CODE_KINDS: Final = frozenset({SMS, "email"})
ISSUED: Final = "issued"
VALIDATED: Final = "validated"
WORKFLOW_APPROVED: Final = "workflow_status_approved"
# Robinhood's answer to a code it rejects; any other refusal ends the verification.
CODE_REFUSED: Final = 400


@dataclass(frozen=True, slots=True)
class Challenge:
    """A workflow's sheriff challenge: its kind (``"prompt"``, ``"sms"``, ...), status and id."""

    kind: str
    status: str
    id: str


def run_verification(state: ClientState, *, device_token: str, workflow_id: str) -> Routine[None]:
    """Carry the verification workflow ``workflow_id`` through, until it is approved.

    Args:
        state: The client's state.
        device_token: The login's device token.
        workflow_id: The workflow the login's 403 answer named.

    Raises:
        VerificationTimeoutError: A step ran out of time; its ``step`` names which.
        UnexpectedResponseError: The workflow start named no machine, or the challenge is of
            a kind the login can't answer.
        RequestFailedError: A request failed, as the request path raised it.
    """
    machine_id = yield from _start_workflow(
        state, device_token=device_token, workflow_id=workflow_id
    )
    inquiries = wire.inquiries_url(machine_id)
    challenge = yield from _read_challenge(state, inquiries)
    if challenge.kind in CODE_KINDS and challenge.status != VALIDATED:
        yield from _answer_code(state, challenge, inquiries)
        return
    if challenge.status != VALIDATED:
        approved = yield from _wait_for_approval(state, challenge)
        if not approved:
            sms = yield from _fall_back_to_sms(state, inquiries)
            yield from _answer_code(state, sms, inquiries)
            return
    yield from _wait_for_completion(state, inquiries)


def _start_workflow(state: ClientState, *, device_token: str, workflow_id: str) -> Routine[str]:
    """Start the workflow's machine and return its id.

    Raises:
        UnexpectedResponseError: The answer names no machine.
    """
    answer = yield from _send(
        state, "POST", wire.MACHINE_URL, wire.machine_body(device_token, workflow_id)
    )
    machine_id = text(answer.value, "id")
    if machine_id is None:
        raise UnexpectedResponseError(
            method="POST",
            url=wire.MACHINE_URL,
            status=answer.status,
            detail="the answer has no machine id",
        )
    return machine_id


def _read_challenge(state: ClientState, inquiries: str) -> Routine[Challenge]:
    """Read the workflow after each pause until it holds a challenge to act on or the wait ends.

    Returns:
        A validated challenge, an app prompt, or an issued SMS or email challenge.

    Raises:
        UnexpectedResponseError: The challenge is of a kind the login can't answer.
        VerificationTimeoutError: No such challenge within the wait.
    """
    start = state.clock.now()
    while state.clock.now() - start < CHALLENGE_READ_SECONDS:
        yield from wait(CHALLENGE_POLL_SECONDS)
        answer = yield from _send(state, "GET", inquiries, None)
        challenge = _challenge(answer.value)
        if challenge is None:
            continue
        if challenge.kind != PROMPT and challenge.kind not in CODE_KINDS:
            raise UnexpectedResponseError(
                method="GET",
                url=inquiries,
                status=answer.status,
                detail=f"the challenge type {challenge.kind!r} isn't one the login can answer",
            )
        if challenge.kind == PROMPT or challenge.status in {ISSUED, VALIDATED}:
            return challenge
    raise VerificationTimeoutError(CHALLENGE_STEP)


def _wait_for_approval(state: ClientState, challenge: Challenge) -> Routine[bool]:
    """Wait for the app approval, reading it after each pause until the approval wait ends.

    Returns:
        True on the first validated status, read no more; False when the wait ran out.
    """
    url = wire.prompt_status_url(challenge.id)
    logger.warning(APPROVE_IN_APP, APPROVAL_SECONDS)
    start = state.clock.now()
    while state.clock.now() - start < APPROVAL_SECONDS:
        yield from wait(APPROVAL_POLL_SECONDS)
        answer = yield from _send(state, "GET", url, None)
        if text(answer.value, "challenge_status") == VALIDATED:
            logger.info(APPROVED)
            return True
    return False


def _fall_back_to_sms(state: ClientState, inquiries: str) -> Routine[Challenge]:
    """Switch the workflow to SMS and return the SMS challenge its answer holds.

    Raises:
        VerificationTimeoutError: The answer holds no SMS challenge, so the approval wait's
            running out ends the verification.
    """
    logger.info(SWITCHING_TO_SMS, APPROVAL_SECONDS)
    answer = yield from _send(state, "POST", inquiries, wire.FALLBACK_BODY)
    challenge = _challenge(answer.value)
    if challenge is None or challenge.kind != SMS:
        raise VerificationTimeoutError(APPROVAL_STEP)
    return challenge


def _answer_code(state: ClientState, challenge: Challenge, inquiries: str) -> Routine[None]:
    """Ask for the code and send it, again after each rejection until the code wait ends.

    Then tell the workflow to continue.

    Raises:
        VerificationTimeoutError: A code was rejected after the code wait ended.
    """
    url = wire.challenge_respond_url(challenge.id)
    prompt = f"Enter the {challenge.kind} verification code sent to your device: "
    start = state.clock.now()
    while True:
        # ``input`` is looked up when called, so a test's stand-in answers it.
        code = yield from blocking(lambda: input(prompt))
        accepted = yield from _send_code(state, url, code)
        if accepted:
            break
        logger.warning(CODE_REJECTED, challenge.kind)
        if state.clock.now() - start >= CODE_SECONDS:
            raise VerificationTimeoutError(CODE_STEP)
    yield from _send(state, "POST", inquiries, wire.FINALIZE_BODY)


def _send_code(state: ClientState, url: str, code: str) -> Routine[bool]:
    """Send ``code`` and return whether Robinhood validated it.

    A 400, or a success answer whose status isn't validated, is a rejected code; any other
    refusal propagates.
    """
    try:
        answer = yield from _send(state, "POST", url, wire.code_body(code))
    except RequestRefusedError as refused:
        if refused.status != CODE_REFUSED:
            raise
        return False
    return text(answer.value, "status") == VALIDATED


def _wait_for_completion(state: ClientState, inquiries: str) -> Routine[None]:
    """Tell the workflow to continue until it reads approved or the wait ends.

    The first send goes at once, and each later one after a pause.

    Raises:
        VerificationTimeoutError: The workflow was not approved within the wait.
    """
    start = state.clock.now()
    while state.clock.now() - start < COMPLETION_SECONDS:
        answer = yield from _send(state, "POST", inquiries, wire.COMPLETION_BODY)
        results = (
            text(answer.value, "type_context", "result"),
            text(answer.value, "verification_workflow", "workflow_status"),
        )
        if WORKFLOW_APPROVED in results:
            return
        yield from wait(COMPLETION_POLL_SECONDS)
    raise VerificationTimeoutError(COMPLETION_STEP)


def _send(state: ClientState, method: Method, url: str, body: JSONValue) -> Routine[Answer]:
    # The request path's ``request`` with its final status kept, so a malformed answer's
    # error can name it; unhooked, since the login sends it.
    return (
        yield from exchange(state, method, url, params=None, json=body, data=None, hooked=False)
    )


def _challenge(value: JSONValue | None) -> Challenge | None:
    """Return the answer's sheriff challenge, or None when it holds no complete one."""
    kind = text(value, "context", "sheriff_challenge", "type")
    status = text(value, "context", "sheriff_challenge", "status")
    challenge_id = text(value, "context", "sheriff_challenge", "id")
    if kind is None or status is None or challenge_id is None:
        return None
    return Challenge(kind=kind, status=status, id=challenge_id)
