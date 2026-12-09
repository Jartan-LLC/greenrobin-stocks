"""The final-gate tool's transfer steps: the $1 deposit, withdrawal and internal transfer.

Each step takes a :class:`~tests.integration.final_gate.transfer_result.TransferContext` and
returns a :class:`~tests.integration.final_gate.transfer_result.Transferred`, which the section
turns into the step's line, its reason line, and the stop or the failure the step's ``then``
gives. From a step's approval until its line is written, the section lists it as one whose
money may have moved, so a stop in between still says so.

The bank deposit and withdrawal move money only in the default account, which the library
alone accepts for them. On a gate account other than the default, each step is the library's
refusal check, and only when that check gave ``raised before sending`` does the default
account's own transfer follow, on a row of its own named ``<step> (default account)``: same
link, its own screen, the send path's safeguards, and its own place on the moved list.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Final, NoReturn, Protocol

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.bank_link import BankDefault
from tests.integration.final_gate.deposit import check_deposit, run_deposit
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.internal_transfer import (
    SecondAccount,
    run_internal_transfer,
)
from tests.integration.final_gate.orders import Ledger
from tests.integration.final_gate.output import (
    RAISED_BEFORE_SENDING,
    GateAccount,
    Outcome,
    skipped,
    step_line,
)
from tests.integration.final_gate.steps import DEPOSIT, INTERNAL_TRANSFER, WITHDRAWAL, Step
from tests.integration.final_gate.transfer_result import (
    GoesOn,
    NeedsFullLogin,
    Stops,
    TransferContext,
    Transferred,
    TransferSkip,
)
from tests.integration.final_gate.withdrawal import check_withdrawal, run_withdrawal

DEFAULT_ROW: Final = "default account"
"""What names a bank transfer's row on the default account, in brackets after the step's name."""

Transfer = Callable[[Step, TransferContext], Transferred]
"""A transfer step's runner: its row and the run's collaborators, to how it ended."""


class TransferRun(Protocol):
    """The run's safeguards and records, as the transfer section uses them."""

    @property
    def gate_account(self) -> GateAccount:
        """The gate account, which the approval screens and the reason lines show."""
        ...

    @property
    def ledger(self) -> Ledger:
        """The lists the run ends with, and each step's outcome."""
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

    def __init__(  # noqa: PLR0913 -- the run, its collaborators and the accounts transfers go to
        self,
        run: TransferRun,
        *,
        client: Client,
        gate: Gate,
        clock: Clock,
        to: SecondAccount | TransferSkip,
        bank: BankDefault | TransferSkip | None,
        on_row: Callable[[Step], None],
    ) -> None:
        """Build the section once the run has read the listing.

        Args:
            run: The run's safeguards and records.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
            clock: The run's clock, for a read-back's wait.
            to: The account the internal transfer sends to, or why none.
            bank: The default account the bank transfers move money in, or why none;
                ``None`` when it is the gate account (``bank_link.bank_default``).
            on_row: Tells the run it is at a bank transfer's default-account row, so a stop
                there counts against that row.
        """
        self._run = run
        self._client = client
        self._gate = gate
        self._clock = clock
        self._bank = bank
        self._on_row = on_row
        self._steps: dict[Step, Transfer] = {
            INTERNAL_TRANSFER: lambda step, context: run_internal_transfer(step, context, to=to)
        }
        self._bank_steps: dict[Step, tuple[Transfer, Transfer]] = {
            DEPOSIT: (check_deposit, run_deposit),
            WITHDRAWAL: (check_withdrawal, run_withdrawal),
        }

    def runs(self, step: Step) -> bool:
        """Whether ``step`` is one of the section's."""
        return step in self._steps or step in self._bank_steps

    def run_step(self, step: Step) -> None:
        """Run ``step``, then write its lines and give the stop or the failure it ends with.

        A bank transfer on a gate account other than the default writes the refusal check's
        line, then its default-account row's, as :meth:`_bank_transfer` gives them.

        Raises:
            FullLoginRequiredError: The session can't be renewed, at the transfer's own request
                or after it was answered; the step's line is written first in the second case.
        """
        bank_step = self._bank_steps.get(step)
        if bank_step is None:
            self._end(step, self._transfer(step, self._steps[step]))
        else:
            self._bank_transfer(step, *bank_step)

    def _bank_transfer(self, step: Step, check: Transfer, send: Transfer) -> None:
        """Send a bank transfer on the gate account when it is the default; else check, then send.

        Only the check's ``raised before sending`` lets the default account's row follow: a
        declined check means no transfer for that step, and any other outcome means none either.
        """
        default = self._bank
        if default is None:
            self._end(step, self._transfer(step, send))
            return
        checked = self._transfer(step, check)
        self._end(step, checked)
        if checked.outcome != Outcome(RAISED_BEFORE_SENDING):
            return
        row = Step(f"{step.name} ({DEFAULT_ROW})", step.section, step.session)
        self._on_row(row)
        if isinstance(default, TransferSkip):
            self._end(row, Transferred(skipped(default.reason)))
            return
        # The row's context keeps the run's settled-cash check, the gate account's: only the
        # internal transfer takes it, and the withdrawal reads its own account's cash.
        self._end(row, self._transfer(row, send, default.account))

    def _context(self, step: Step, account: GateAccount) -> TransferContext:
        return TransferContext(
            self._client,
            self._gate,
            account,
            lambda: self._run.check_terminal(step),
            self._run.cash_short,
            self._clock,
            lambda: self._mark_moved(step),
        )

    def _transfer(
        self, step: Step, runner: Transfer, account: GateAccount | None = None
    ) -> Transferred:
        try:
            return runner(step, self._context(step, account or self._run.gate_account))
        except FullLoginRequiredError:
            # Each transfer call sends the request that moves the money last, so a lost session
            # that escapes it came at that request or before: refused with a 401 or never sent,
            # nothing moved.
            self._unmark_moved(step)
            raise

    def _unmark_moved(self, step: Step) -> None:
        self._run.ledger.moved.remove(step.name)

    def _mark_moved(self, step: Step) -> None:
        self._run.ledger.moved.add(step.name)

    def _end(self, step: Step, transferred: Transferred) -> None:
        """Record a transfer step's lines, then the stop or the failure it gives."""
        # A step whose line says whether the transfer was sent comes off the moved list; a lost
        # session after the transfer keeps it listed, since the run stops on it.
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
