"""The final-gate tool's transfer steps: the $1 deposit, withdrawal and internal transfer.

Each step takes a :class:`~tests.integration.final_gate.transfer_result.TransferContext` and
returns a :class:`~tests.integration.final_gate.transfer_result.Transferred`, which the section
turns into the step's line, its reason line, and the stop or the failure the step's ``then``
gives. From a step's approval until its line is written, the section lists it as one whose
money may have moved, so a stop in between still says so.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import NoReturn, Protocol

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.deposit import run_deposit
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.internal_transfer import (
    NO_SINGLE_DEFAULT,
    SecondAccount,
    run_internal_transfer,
)
from tests.integration.final_gate.output import GateAccount, Outcome, step_line
from tests.integration.final_gate.steps import DEPOSIT, INTERNAL_TRANSFER, WITHDRAWAL, Step
from tests.integration.final_gate.transfer_result import (
    GoesOn,
    NeedsFullLogin,
    Stops,
    TransferContext,
    Transferred,
    TransferSkip,
)
from tests.integration.final_gate.withdrawal import run_withdrawal


class TransferRun(Protocol):
    """The run's safeguards and records, as the transfer section uses them."""

    @property
    def gate_account(self) -> GateAccount:
        """The gate account, which the approval screens and the reason lines show."""
        ...

    def check_terminal(self, step: Step) -> None:
        """Stop the run at its first prompt when the owner's input isn't a terminal."""
        ...

    def cash_short(self, most: Decimal) -> str | None:
        """Why the gate account's settled cash doesn't cover ``most``; ``None`` when it does."""
        ...

    def end_step(self, step: Step, outcome: Outcome, lines: Sequence[str]) -> None:
        """Record ``step``'s outcome and write its lines."""
        ...

    def stop(self, step: Step, cause: str) -> NoReturn:
        """Stop the run at ``step`` with ``cause``."""
        ...

    def fail(self, step: Step) -> None:
        """Fail the run at its end for ``step``."""
        ...


class TransferSection:
    """The transfer steps, and the ones whose money may have moved."""

    def __init__(self, run: TransferRun, *, client: Client, gate: Gate, clock: Clock) -> None:
        """Build the section; the run sets :attr:`second` once it has read the listing.

        Args:
            run: The run's safeguards and records.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
            clock: The run's clock, for a read-back's wait.
        """
        self._run = run
        self._client = client
        self._gate = gate
        self._clock = clock
        self.second: SecondAccount | TransferSkip = TransferSkip(NO_SINGLE_DEFAULT)
        """The account the internal transfer sends to, or why none."""
        # Steps approved whose step line isn't written yet: their money may have moved.
        self._moved: list[str] = []
        self._steps: dict[Step, Callable[[Step, TransferContext], Transferred]] = {
            DEPOSIT: run_deposit,
            WITHDRAWAL: run_withdrawal,
            INTERNAL_TRANSFER: lambda step, context: run_internal_transfer(
                step, context, to=self.second
            ),
        }

    @property
    def moved(self) -> Sequence[str]:
        """The steps whose money may have moved and whose line isn't written, by name."""
        return self._moved

    def runs(self, step: Step) -> bool:
        """Whether ``step`` is one of the section's."""
        return step in self._steps

    def run_step(self, step: Step) -> None:
        """Run ``step``, then write its lines and give the stop or the failure it ends with.

        Raises:
            FullLoginRequiredError: The session can't be renewed, at the transfer's own request
                or after it was answered; the step's line is written first in the second case.
        """
        self._end(step, self._transfer(step))

    def _context(self, step: Step) -> TransferContext:
        return TransferContext(
            self._client,
            self._gate,
            self._run.gate_account,
            lambda: self._run.check_terminal(step),
            self._run.cash_short,
            self._clock,
            lambda: self._mark_moved(step),
        )

    def _transfer(self, step: Step) -> Transferred:
        try:
            return self._steps[step](step, self._context(step))
        except FullLoginRequiredError:
            # Raised at the transfer's own request, a lost session means it was refused with a
            # 401 or never sent: nothing moved.
            self._unmark_moved(step)
            raise

    def _unmark_moved(self, step: Step) -> None:
        if step.name in self._moved:
            self._moved.remove(step.name)

    def _mark_moved(self, step: Step) -> None:
        if step.name not in self._moved:
            self._moved.append(step.name)

    def _end(self, step: Step, transferred: Transferred) -> None:
        """Record a transfer step's lines, then the stop or the failure it gives."""
        # The step's line now says whether the transfer was sent; a lost session after the
        # transfer keeps it listed, since the run stops on it.
        if not isinstance(transferred.then, NeedsFullLogin):
            self._unmark_moved(step)
        outcome = transferred.outcome
        reason = transferred.reason
        self._run.end_step(
            step, outcome, [step_line(step.name, outcome), *([reason] if reason else [])]
        )
        if isinstance(transferred.then, Stops):
            self._run.stop(step, transferred.then.cause)
        if isinstance(transferred.then, NeedsFullLogin):
            raise transferred.then.error
        if transferred.then is GoesOn.FAILS_RUN:
            self._run.fail(step)
