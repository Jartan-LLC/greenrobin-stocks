"""What a transfer step takes from the run and gives it back.

The $1 deposit, the $1 withdrawal and the $1 internal transfer each take a
:class:`TransferContext` and return a :class:`Transferred`, and the run records each the same
way: the step line, the reason line when there is one, then the stop or the failure its ``then``
gives.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.output import GateAccount, Outcome

CHECK_HISTORY: Final = "check the app's history"
"""Ends a transfer step's line when the money may have moved and its record isn't shown."""
TRANSFER_NOT_SENT: Final = "not sent"
"""Starts a transfer step's line when nothing of its request reached Robinhood."""


@dataclass(frozen=True)
class TransferSkip:
    """Why a transfer is skipped with nothing sent.

    Attributes:
        reason: The reason its step line gives.
    """

    reason: str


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
