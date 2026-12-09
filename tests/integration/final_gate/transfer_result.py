"""What a transfer step takes from the run and gives it back.

The $1 deposit, the $1 withdrawal and the $1 internal transfer each take a
:class:`TransferContext` and return a :class:`Transferred`, and the transfer section
(``transfer_section.py``) records each the same way: the step line, the reason line when there
is one, then the stop or the failure its ``then`` gives.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, TypeVar

from greenrobin_stocks import (
    Client,
    FullLoginRequiredError,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core.clock import Clock
from greenrobin_stocks._request.errors import unsent
from tests.integration.final_gate.gate import Armed, Declined, Gate, window_approved
from tests.integration.final_gate.output import GateAccount, Outcome, Screen
from tests.integration.final_gate.safeguards import is_refusal

CHECK_HISTORY: Final = "check the app's history"
"""Ends a transfer step's line when the money may have moved and its record isn't shown."""
TRANSFER_NOT_SENT: Final = "not sent"
"""Starts a transfer step's line when nothing of its request reached Robinhood."""
PRE_CREATE_PATH: Final = "transfer/pre_create/"
"""How the URL of the internal transfer's first POST ends, as the library's error guide names it."""


@dataclass(frozen=True)
class TransferSkip:
    """Why a transfer is skipped with nothing sent.

    Attributes:
        reason: The reason its step line gives.
    """

    reason: str


class FailedSend(enum.Enum):
    """What a transfer call's failure shows about its requests, by :func:`failed_send`."""

    REFUSED = "refused"
    """Robinhood refused it: nothing was made."""
    NOT_SENT = "not sent"
    """Nothing reached Robinhood."""
    NOT_SENT_AFTER_PRE_CREATE = "not sent after pre_create"
    """The internal transfer's pre_create went out, and its create, the request that moves the
    money, never reached Robinhood: the one call that sends a request before the transfer's."""
    POSSIBLY_SENT = "possibly sent"
    """The transfer may have been made."""


def failed_send(exc: Exception, window: Armed | None) -> FailedSend:
    """Classify a transfer call's failure, the one rule every transfer step words its line by.

    Args:
        exc: What the transfer call raised.
        window: The approval window it ran in, or ``None`` when the step raised before it.

    Returns:
        :attr:`FailedSend.REFUSED` for a refusal (``safeguards.is_refusal``);
        :attr:`FailedSend.NOT_SENT` when the window let nothing out, or let out only the request
        the library's error shows never reached Robinhood;
        :attr:`FailedSend.NOT_SENT_AFTER_PRE_CREATE` when that request came after pre_create,
        or when the library stopped on pre_create's answer (:func:`_stopped_before_create`); else
        :attr:`FailedSend.POSSIBLY_SENT`, which errs toward money that may have moved.
    """
    if is_refusal(exc):
        return FailedSend.REFUSED
    if window is None or not window_approved(window):
        return FailedSend.NOT_SENT
    if isinstance(exc, RequestFailedError) and unsent(exc):
        # Each approved request is a distinct one, and the failed one is the last approved.
        return (
            FailedSend.NOT_SENT if len(window.given) == 1 else FailedSend.NOT_SENT_AFTER_PRE_CREATE
        )
    if _stopped_before_create(exc):
        return FailedSend.NOT_SENT_AFTER_PRE_CREATE
    return FailedSend.POSSIBLY_SENT


def _stopped_before_create(exc: Exception) -> bool:
    """Whether the library stopped on pre_create's answer, before it sent create.

    Its error guide says an ``UnexpectedResponseError`` whose ``url`` ends
    :data:`PRE_CREATE_PATH` and that carries no note was raised before create was sent. A
    note says the transfer may have been made.
    """
    return (
        isinstance(exc, UnexpectedResponseError)
        and exc.url.endswith(PRE_CREATE_PATH)
        and not getattr(exc, "__notes__", None)
    )


@dataclass(frozen=True)
class TransferContext:
    """What a transfer step uses of the run.

    Attributes:
        client: The run's client, every non-GET request through ``gate``.
        gate: The approval gate.
        account: The gate account, which the approval screens and the reason line show.
        check_terminal: The run's first-arm check that its input is a terminal; it raises the
            run's stop when it isn't.
        cash_short: The run's check that settled cash covers an amount: why it doesn't, or
            ``None`` when it does.
        clock: The run's clock, for a read-back's wait.
        on_approve: Runs at each approval of the step's request, before it is let out, so the
            run can say the transfer may have been sent if it stops before the step's line.
    """

    client: Client
    gate: Gate
    account: GateAccount
    check_terminal: Callable[[], None]
    cash_short: Callable[[Decimal], str | None]
    clock: Clock
    on_approve: Callable[[], None]


_T = TypeVar("_T")


@dataclass(frozen=True)
class NotSent:
    """A transfer call that gave no answer: the owner declined a screen, or the call raised.

    Attributes:
        window: The approval window, or ``None`` when the step raised before it opened.
        error: What the call raised; ``None`` when the owner declined.
    """

    window: Armed | None
    error: Exception | None


def send_transfer(
    context: TransferContext, screen: Screen, call: Callable[[], _T], *, approvals: int = 1
) -> _T | NotSent:
    """Make a transfer call once, its every request on its own approval and never resent.

    Args:
        context: The run's collaborators.
        screen: What each approval screen shows.
        call: The transfer call.
        approvals: How many distinct requests the call sends.

    Returns:
        The call's answer, or :class:`NotSent` when the owner declined or the call raised.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    context.check_terminal()
    window: Armed | None = None
    try:
        with context.gate.armed(
            screen, resend=False, approvals=approvals, on_approve=context.on_approve
        ) as window:
            return call()
    except Declined:
        return NotSent(window, None)
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return NotSent(window, exc)


class GoesOn(enum.Enum):
    """A transfer step's end that lets the run go on."""

    UNCHANGED = "unchanged"
    """The step's line is all it adds."""
    FAILS_RUN = "fails run"
    """The step failed, which fails the run at its end."""


@dataclass(frozen=True)
class Stops:
    """A transfer step's end that stops the run.

    Attributes:
        cause: The stop's cause.
    """

    cause: str


@dataclass(frozen=True)
class NeedsFullLogin:
    """A transfer step's end, after its request was answered, that stops the run for a full login.

    The step's line is written first, so a stop after money may have moved still says so.

    Attributes:
        error: The error the step caught, which the run raises again after the step's line.
    """

    error: FullLoginRequiredError


@dataclass(frozen=True)
class Transferred:
    """How a transfer step ended, and what that means for the run.

    Attributes:
        outcome: The step's outcome, which its step line words.
        reason: The reason line after a refusal Robinhood answered; ``None`` otherwise.
        then: What the run does next: goes on, unchanged or failed, stops with a cause, or
            stops for a full login; each step's module says which of its ends gives which.
    """

    outcome: Outcome
    reason: str | None = None
    then: GoesOn | Stops | NeedsFullLogin = GoesOn.UNCHANGED
