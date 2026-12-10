"""The final gate's refresh after a real 401: one read sent with a made-up access token.

The live suite's refresh check expires the session in memory, so the library renews it
before a read and Robinhood never refuses a token. This step has Robinhood refuse one. On the
owner's approval it puts :data:`BROKEN_ACCESS_TOKEN` in the client's current session, in
memory only, its ``issued_at`` set to the client's clock so no renewal by age comes first,
and reads the user profile once, with the gate refusing every request but a GET and the
session's refresh. Robinhood answers the read 401; the session hook then sends the refresh
grant, with no ``Authorization``, and the read once more. The renewed pair replaces the
stored session, as any renewal's does. A refused refresh raises ``FullLoginRequiredError``,
which stops the run with the setup instruction; its step line names the refusal the error
chains, by ``output.error_kind`` and its body's key names, or says there is none. A read that
fails otherwise, or is answered with the broken token, puts the session back as it was and
fails the step. The outcome names no token or value.
"""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from greenrobin_stocks import Client, FullLoginRequiredError, RequestRefusedError
from greenrobin_stocks._sessions.state import SessionState, make_current, replace_current
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.orders import OrderDesk
from tests.integration.final_gate.output import (
    DECLINED,
    GateAccount,
    Outcome,
    body_keys,
    error_kind,
    failed,
    note_screen,
    skipped,
    step_line,
)
from tests.integration.final_gate.steps import REFRESH_AFTER_401, Step

BROKEN_ACCESS_TOKEN: Final = "final-gate-made-up-access-token"  # noqa: S105 -- made up, so Robinhood refuses it
NO_SESSION: Final = "no stored session to renew"
RENEWED_ROTATED: Final = "renewed after the 401, pair rotated, read answered"
RENEWED_KEPT: Final = "renewed after the 401, refresh token kept, read answered"
NOT_RENEWED: Final = "read answered with the broken token, no renewal"
REFRESH_REFUSED: Final = "refresh refused"
"""The start of the step's outcome when the refresh is refused, printed before the setup
instruction."""
NO_CAUSE: Final = "no cause"
"""What the refused line names when the error chains no refusal: in this step, a refresh
answered with success but without both tokens."""

SCREEN_LINES: Final = (
    "call: load_user_profile(), with the access token replaced in memory by a made-up one",
    "Robinhood is expected to answer 401; the library then sends the refresh grant, with no "
    "Authorization, and the read once more",
    "the renewed pair replaces the stored session; if Robinhood refuses the refresh, the run "
    "stops and the session needs setup_session with the owner present",
)


def refused_outcome(error: FullLoginRequiredError) -> str:
    """Word the step's outcome when the session can't be renewed.

    Args:
        error: What the step's read raised.

    Returns:
        ``refresh refused, <error_kind of the chained cause>``, with ``, body keys <names>``
        after it for a ``RequestRefusedError`` whose body is a JSON object; ``refresh refused,
        no cause`` when the error chains nothing.
    """
    cause = error.__cause__
    if cause is None:
        return f"{REFRESH_REFUSED}, {NO_CAUSE}"
    keys = body_keys(cause.body) if isinstance(cause, RequestRefusedError) else None
    return f"{REFRESH_REFUSED}, {error_kind(cause)}" + ("" if keys is None else f", {keys}")


@dataclass(frozen=True)
class RefreshChecked:
    """The step's outcome, and whether it fails the run.

    Attributes:
        outcome: What its step line says after the step's name.
        failed: Whether the run fails on it: the read failed, or no renewal answered it.
    """

    outcome: Outcome
    failed: bool = False


def check_refresh(
    step: Step,
    *,
    client: Client,
    gate: Gate,
    account: GateAccount,
    check_terminal: Callable[[], None],
) -> RefreshChecked:
    """Run the refresh after a real 401 on ``client``'s stored session.

    Args:
        step: The step's row of the step table.
        client: The run's client, logged in from its stored session.
        gate: The approval gate.
        account: The gate account, which the approval screen shows.
        check_terminal: The run's first-prompt check that its input is a terminal.

    Returns:
        The outcome: skipped, with nothing sent, without a session that has a refresh and a
        device token; declined; renewed, the pair rotated or its refresh token kept; or a
        failure, the session put back as it was.

    Raises:
        FullLoginRequiredError: Robinhood refused the refresh; the session can't be renewed.
    """
    state = client._state
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None or not current.record.refresh_token or not current.record.device_token:
        return RefreshChecked(skipped(NO_SESSION))
    check_terminal()
    if not gate.ask(note_screen(SCREEN_LINES, account.screen(step.name))):
        return RefreshChecked(DECLINED)
    record = dataclasses.replace(
        current.record, access_token=BROKEN_ACCESS_TOKEN, issued_at=state.clock.now()
    )
    broken = dataclasses.replace(current, record=record)
    make_current(state, broken)

    def renewed() -> None:
        with gate.refusing():
            client.load_user_profile()

    def not_renewed(exc: Exception) -> RefreshChecked:
        replace_current(state, broken, current)
        return RefreshChecked(Outcome(failed(exc)), failed=True)

    refused = attempt(renewed, not_renewed)
    if refused is not None:
        return refused
    after = sessions.current
    if after is None or after.record.access_token == BROKEN_ACCESS_TOKEN:
        replace_current(state, broken, current)
        return RefreshChecked(Outcome(NOT_RENEWED), failed=True)
    rotated = after.record.refresh_token != current.record.refresh_token
    return RefreshChecked(Outcome(RENEWED_ROTATED if rotated else RENEWED_KEPT))


class RefreshSection:
    """The session section's one step, the refresh after a real 401."""

    def __init__(self, desk: OrderDesk, *, client: Client, gate: Gate) -> None:
        """Run the step on ``client`` through ``gate``, writing its line on ``desk``.

        Args:
            desk: The run's order desk, which writes the step's line and records a failure.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
        """
        self._desk = desk
        self._client = client
        self._gate = gate

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """The step's runner."""
        return {REFRESH_AFTER_401: self._refresh_after_401}

    def _refresh_after_401(self, step: Step) -> Outcome:
        try:
            checked = check_refresh(
                step,
                client=self._client,
                gate=self._gate,
                account=self._desk.gate_account,
                check_terminal=lambda: self._desk.check_terminal(step),
            )
        except FullLoginRequiredError as error:
            self._desk.write([step_line(step.name, refused_outcome(error))])
            raise
        if checked.failed:
            self._desk.fail(step)
        return checked.outcome
