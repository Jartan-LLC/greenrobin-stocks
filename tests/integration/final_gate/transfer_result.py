"""What a transfer step gives the run: its outcome, and whether the run goes on or stops.

The $1 deposit, the $1 withdrawal and the $1 internal transfer each return a
:class:`Transferred`, and the run records each the same way: the step line, the reason line
when there is one, then the stop or the failure its ``run`` gives.
"""

import enum
from dataclasses import dataclass

from greenrobin_stocks import FullLoginRequiredError
from tests.integration.final_gate.output import Outcome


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
        run: Whether the run goes on, unchanged or failed, stops with a cause, or stops for a
            full login; each step's module says which of its ends gives which.
    """

    outcome: Outcome
    reason: str | None = None
    run: GoesOn | Stops | NeedsFullLogin = GoesOn.UNCHANGED
