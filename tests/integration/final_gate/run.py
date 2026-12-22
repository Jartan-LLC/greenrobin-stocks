"""The final-gate tool's run core: the steps of the table, every safeguard, decline and stop.

``run`` takes its collaborators (the client, the approval gate, which carries the owner's
input and the output stream, and a clock) and returns the exit code, so the offline tests
drive it on the harness client through the real gate. It reads the gate account and its day
trades first, then picks the instrument of each role the owner didn't name (``picks.py``),
builds the stock, option, spread, crypto, official API and product sections and asks each chosen
order step's planner, or each product row's, for its planned figures, then shows one
confirmation screen (``confirmation.py``): any answer but the approval word stops the run with
nothing sent. The planners make reads only, which the gate lets
out before any approval. Then it runs each step of the table in order, the read-only checks and
the steps of the sections its selection chose (``selection.py``), each by its section's runner:
``refresh_check.RefreshSection``, ``stock_section.StockSection``,
``option_section.OptionSection``, ``product_section.ProductSection``, and the spread, crypto,
official API, watchlist and transfer sections. Before each order the step takes every
safeguard on the values it will send; a refusal or a decline skips that step and the run goes
on, while Robinhood's surprises and the tool's own safety stops end the order section at once.
The order machinery the run and every section share, the gate's window, the read-back, the
cancel and the lists the run ends with, is ``orders.OrderDesk``.
The steps that ask Robinhood whether it takes a form (a price with trailing zeros, the
quantity ``"1.0"``) take its refusal (``refusals.refuses_the_request``) as their answer: the
step line and the reason line record it, and the run goes on. The debit spreads (SPX's on-tick
control, then SPX's off-tick spread, then XSP's, then SPX's spread at $3.05 on the off-tick
spread's legs; those two the steps allowed to cost more than ``COST_CAP``, up to
``OFF_TICK_COST_CAP`` and ``SCHEDULE_COST_CAP``) are the spread section's
(``spread_section.py``), each by its rule in ``spreads.SPREAD_RULES``; the run gives it the
approval, the cancel and the stops. A rejected, failed or cancelled spread is a line,
not a stop, as is a refusal of its POST (``refusals.is_refusal``), and a line that doesn't answer
the step's question (``spreads.answers``, or ``spreads.refusal_answers`` for a refused POST) leaves
it open (:attr:`Ran.UNANSWERED`). The off-tick spread is called with the gate refusing every
order request, and the library's refusal (``spreads.library_refused``) is its line.
A read-only option check places nothing: one that fails prints its failure and the run goes on.

Every read and order that takes an account number gets the gate account's, apart from the
account-filter check's one read and the internal transfer's validation read and two POSTs,
which also name a second account of the login. Each order this run places is cancelled, or
sold back, before the next step, and a cancel names only an id this run recorded; a resting
order is re-read first, so a fill is a round trip to unwind. An order counts as possibly open
from the moment its approval is typed. A step that fails, or a chosen section whose every order
step was skipped, fails the run with a closing line. The run prints step lines, the approval
screens (through the gate), the reason line after a rejection Robinhood answered, each cancel's
reply by its shape (``output.reply_shape``), and the closing lists, by step name only.
"""

import datetime
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, NoReturn

from greenrobin_stocks import (
    Account,
    Client,
    FullLoginRequiredError,
    OptionInstrument,
    OptionTickSchedule,
    UnifiedTransfer,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.bank_link import ROUTING_UNVERIFIED, BankDefault, bank_default
from tests.integration.final_gate.confirmation import (
    CONFIRMATION_DECLINED,
    DEFAULT_ACCOUNT,
    NO_OPTIONS_LEVEL,
    Confirmation,
    Plan,
    confirmation_screen,
    todays_transfers,
)
from tests.integration.final_gate.crypto import CryptoSection
from tests.integration.final_gate.crypto_trading_api import CryptoTradingApiSection
from tests.integration.final_gate.gate import Gate, UnclearableTerminal
from tests.integration.final_gate.internal_transfer import (
    SecondAccount,
    second_account,
)
from tests.integration.final_gate.option_section import OptionSection
from tests.integration.final_gate.orders import (
    OrderDesk,
    RefusedStep,
    Skip,
    StepDeclined,
    Stop,
)
from tests.integration.final_gate.output import (
    DECLINED,
    Outcome,
    Ran,
    closing_lines,
    error_kind,
    listing_labels,
    rejected,
    skipped,
    step_line,
    stop_lines,
)
from tests.integration.final_gate.picked import Picks
from tests.integration.final_gate.picks import (
    DEFAULT_CRYPTO_PAIR,
    DEFAULT_STOCK,
    NOT_PICKED,
    PAIR_WHY,
    STOCK_WHY,
    XSP_SYMBOL,
    Pick,
    SpxLegs,
    chain_multileg,
    default,
    given,
    pick_call,
    pick_leg,
    pick_spx_legs,
    unusable,
)
from tests.integration.final_gate.product_section import NO_PRODUCT_STEP, ProductSection
from tests.integration.final_gate.products import ProductStep
from tests.integration.final_gate.refresh_check import RefreshSection
from tests.integration.final_gate.safeguards import (
    day_trade_count,
    stock_round_trips_allowed,
)
from tests.integration.final_gate.selection import EVERY_SECTION, Selection, in_order
from tests.integration.final_gate.spread_section import SpreadSection, spreads_allowed
from tests.integration.final_gate.spreads import (
    SpreadLegs,
)
from tests.integration.final_gate.steps import (
    ACCOUNT_READS,
    CONFIRMATION,
    STEPS,
    XSP_BUY,
    GateSection,
    Step,
)
from tests.integration.final_gate.stock_section import StockSection
from tests.integration.final_gate.transfer_day import (
    INTERNAL_TRANSFERS_A_DAY,
    day_window,
    internal_today,
)
from tests.integration.final_gate.transfer_result import TransferSkip
from tests.integration.final_gate.transfer_section import TransferSection
from tests.integration.final_gate.watchlists import WatchlistSection
from tests.integration.live_login import SETUP_MESSAGE

FAILED_EXIT: Final = 1
"""The exit code of a run that stopped, or ended with a round trip unfinished or a failure."""

FAILED_STEP: Final = "failed: "
"""The start of the closing line naming a step that failed, which fails the run."""

EVERY_STEP_SKIPPED: Final = "every order step skipped in "
"""The start of the closing line naming a chosen section that placed nothing, with each
step's reason; it fails the run."""

NO_XSP_OPTION: Final = "no XSP option"
NOT_READ: Final = "not read"
NO_INTERNAL_LEFT: Final = "no internal transfer left today"
NO_GATE_DEFAULT: Final = "no single default account"
"""The stop's cause when no ``--account`` names the gate account and the listing has no single
default account with a number to take as it."""

STOCK_ROLE: Final = "resting and penny stock"
FRACTIONAL_ROLE: Final = "fractional stock"
OPTION_ROLE: Final = "equity option"
XSP_ROLE: Final = "XSP option"
SPREAD_ROLE: Final = "XSP spread option"
SPX_ROLES: Final = ("SPX spread bought leg", "SPX spread sold leg")
SCHEDULE_ROLES: Final = ("SPX $3.05 spread bought leg", "SPX $3.05 spread sold leg")
PAIR_ROLE: Final = "crypto pair"


@dataclass(frozen=True)
class _OrderSections:
    """The sections built before the confirmation, whose order steps' plans it shows."""

    stepped: tuple[
        StockSection, OptionSection, SpreadSection, CryptoSection, CryptoTradingApiSection
    ]
    """The sections giving one planner and one runner per order step."""
    products: ProductSection
    """The product section, planning and running one row per product of its step."""


_SENT_NOTHING: Final = frozenset({Ran.SKIPPED, Ran.RULED_OUT})
"""The steps that count toward a chosen section that sent nothing; a decline is the owner's
answer and doesn't."""
_UNPROVEN: Final = frozenset({Ran.SKIPPED, Ran.DECLINED, Ran.UNCONFIRMED, Ran.UNANSWERED})
"""The steps that keep the passing tag in place; the crypto steps the account's kind rules
out don't, since with a crypto account the crypto orders run and without one the
no-crypto-account check does."""


@dataclass(frozen=True)
class RunArguments:
    """The instruments and the gate account a run is started with, by role.

    A role left ``None`` is picked by the run, as ``picks.py`` describes.

    Attributes:
        stock: The stock of the resting buys and the penny round trip.
        fractional_stock: The stock of the fractional round trip.
        option_id: The equity option contract's id.
        xsp_option_id: The XSP contract's id, for the XSP orders and the read-only option
            checks.
        xsp_spread_option_id: The id of the XSP contract the debit spread sells; it buys
            ``xsp_option_id``.
        account_number: The gate account's number; ``None`` for the listing's default.
        product_contracts: The contract each product's order is placed on, by product.
        crypto_pair: The crypto pair's asset code, for the crypto section.
        only: The sections ``--only`` names, which the command passes to ``read_selection``.
        selection: The sections the run runs; every section unless given. The
            run picks only the instruments its sections need, the XSP option always, for
            the read-only option checks.
    """

    stock: str | None = None
    fractional_stock: str | None = None
    option_id: str | None = None
    xsp_option_id: str | None = None
    xsp_spread_option_id: str | None = None
    account_number: str | None = None
    product_contracts: Mapping[str, str] = field(default_factory=dict[str, str])
    crypto_pair: str | None = None
    only: frozenset[GateSection] = frozenset()
    selection: Selection = EVERY_SECTION


@dataclass(frozen=True)
class Ended:
    """How a run ended, as the command reads it to decide whether the passing tag moves.

    Attributes:
        code: The exit code :func:`run` returns.
        not_run: The steps of the chosen sections that didn't run or left their question
            open, in run order: each skipped, held or declined, except the crypto steps the
            account's kind rules out, each transfer left unconfirmed, each whose answer left its
            question open, the step a stop came at, and each the run never reached because its
            section ended early. A pass with any of them leaves the passing tag where it is.
    """

    code: int
    not_run: tuple[str, ...]


def run_ended(
    arguments: RunArguments,
    *,
    client: Client,
    gate: Gate,
    clock: Clock,
    product_steps: Sequence[ProductStep] = (),
) -> Ended:
    """Run the final gate's steps as :func:`run` does, and say which steps didn't run.

    Takes and raises what :func:`run` does.

    Returns:
        The exit code and the steps of the chosen sections that didn't run.
    """
    ran = _Run(arguments, client=client, gate=gate, clock=clock, product_steps=product_steps)
    code = ran.run()
    return Ended(code, ran.not_run())


def run(
    arguments: RunArguments,
    *,
    client: Client,
    gate: Gate,
    clock: Clock,
    product_steps: Sequence[ProductStep] = (),
) -> int:
    """Run the final gate's steps on ``client``, every non-GET request through ``gate``.

    Args:
        arguments: The instruments and the gate account.
        client: A logged-in client whose HTTP client passes each request to ``gate``.
        gate: The approval gate, reading the owner's answers and showing its screens. The
            step lines and the closing lists go to its ``stdout``, and the run stops at its
            confirmation screen unless its ``stdin`` is a terminal.
        clock: The clock every wait reads and advances.
        product_steps: The product steps to run; the run never collects them itself.

    Returns:
        0 when the run went through, the XSP buy limit's 4xx rejection included; :data:`FAILED_EXIT`
        when it stopped, or ended with a round trip unfinished or a step failed. A watchlist
        left still open, such as both lists after an accepted duplicate, doesn't fail the run:
        the owner deletes it in the app, and the steps it skipped keep the passing tag in place.

    Raises:
        BaseException: A Ctrl-C, or an error the run doesn't handle, raised again after the
            stop lines, which name it by class.
    """
    return run_ended(
        arguments, client=client, gate=gate, clock=clock, product_steps=product_steps
    ).code


@dataclass(frozen=True)
class _HistoryRecords:
    """The transfer history as read at the account reads."""

    records: Sequence[UnifiedTransfer]


@dataclass(frozen=True)
class _HistoryNotRead:
    """A transfer history read at the account reads that failed, with its error."""

    error: Exception


@dataclass(frozen=True, kw_only=True)
class AccountRead:
    """What the account reads gave, read once before any step and never changed after.

    Attributes:
        number: The gate account's number.
        type: Its type, ``cash`` or ``margin``.
        level: Its options level in effect, or ``None`` when its record gives none.
        day_trades: Its recent day-trade count.
        numbers: Its number, then every other number the listing holds.
        others: Each other number's listing label, ``A<n>``.
        accounts: The listing.
        second: The account the internal transfer sends to, or why none.
        bank: The default account the bank transfers move money in, or why none; ``None``
            when it is the gate account.
        trips_allowed: How many stock round trips the day-trade count allows.
    """

    number: str
    type: str
    level: str | None
    day_trades: int
    numbers: tuple[str, ...]
    others: Mapping[str, str]
    accounts: Sequence[Account]
    second: SecondAccount | TransferSkip
    bank: BankDefault | TransferSkip | None
    trips_allowed: int


class _Run:
    def __init__(
        self,
        arguments: RunArguments,
        *,
        client: Client,
        gate: Gate,
        clock: Clock,
        product_steps: Sequence[ProductStep],
    ) -> None:
        self._arguments = arguments
        self._product_steps = tuple(product_steps)
        self._client = client
        self._gate = gate
        self._clock = clock
        self._desk = OrderDesk(client=client, gate=gate, clock=clock)
        # None when the transfers section doesn't run.
        self._history: _HistoryRecords | _HistoryNotRead | None = None
        self._sections = arguments.selection.sections
        # The step a Ctrl-C's stop lines name; set only by _arrive.
        self._at: str
        self._arrive(ACCOUNT_READS)
        self._reached = 0
        # The row the run is at: the step reached, or a row a section runs of it on its own,
        # such as a bank transfer's on the default account, so a stop there is a stop at that row.
        self._row: Step | None = None
        self._stopped = False
        self._account: AccountRead | None = None

    @property
    def _read(self) -> AccountRead:
        """The account reads, which every step after them takes."""
        if self._account is None:
            raise RuntimeError("the account reads come first")
        return self._account

    def run(self) -> int:
        try:
            account_line = self._read_account()
            self._read_transfers()
            self._desk.write([account_line])
            picks = self._pick()
            orders = self._order_sections(picks)
            self._confirm(picks, self._plans(orders))
            self._run_steps(orders)
        except Stop as stop:
            self._stopped = True
            self._desk.write(self._stop_report(stop.step, stop.cause))
            return FAILED_EXIT
        except FullLoginRequiredError:
            self._stopped = True
            self._desk.write([SETUP_MESSAGE, *self._closing_lines()])
            return FAILED_EXIT
        except BaseException as exc:
            # A Ctrl-C during a wait comes while a real order rests: the owner needs the lists.
            # The line names only the exception's type, since its message may hold an account
            # number the screens never show; the traceback that follows carries the message.
            self._desk.write(self._stop_report(self._at, type(exc).__name__))
            raise
        failed = [f"{FAILED_STEP}{name}" for name in self._desk.ledger.failures.names]
        failed += self._sections_that_sent_nothing()
        self._desk.write([*self._closing_lines(), *failed])
        return FAILED_EXIT if self._desk.ledger.unfinished or failed else 0

    def _stop_report(self, step: str, cause: str) -> list[str]:
        desk = self._desk
        return stop_lines(
            step,
            cause,
            still_open=desk.ledger.still_open.names,
            unfinished=desk.ledger.unfinished.names,
            moved=desk.ledger.moved.names,
        )

    def _closing_lines(self) -> list[str]:
        desk = self._desk
        return closing_lines(
            desk.ledger.still_open.names,
            desk.ledger.unfinished.names,
            moved=desk.ledger.moved.names,
        )

    def _sections_that_sent_nothing(self) -> list[str]:
        lines: list[str] = []
        for section in in_order(self._arguments.selection.chosen):
            found = [
                (step, outcome)
                for step, outcome in self._desk.ledger.outcomes
                if step.section is section
            ]
            if found and all(outcome.ran in _SENT_NOTHING for _, outcome in found):
                reasons = "; ".join(step_line(step.name, outcome) for step, outcome in found)
                lines.append(f"{EVERY_STEP_SKIPPED}{section.value}: {reasons}")
        return lines

    def not_run(self) -> tuple[str, ...]:
        unrun = [step for step, outcome in self._desk.ledger.outcomes if outcome.ran in _UNPROVEN]
        recorded = {step for step, _ in self._desk.ledger.outcomes}
        # A step the run stopped at, with no line of its own or one written without an
        # outcome, didn't run to an answer.
        if self._stopped and self._row is not None and self._row not in recorded:
            unrun.append(self._row)
        unrun += STEPS[self._reached :]
        chosen = self._arguments.selection.chosen
        return tuple(step.name for step in unrun if step.section in chosen)

    def _order_sections(self, picks: Picks) -> _OrderSections:
        """Build the sections whose order steps plan before the confirmation, from the picks.

        Their constructors only keep their arguments (the official API's also draws its limit
        buy's client order id), so building them before the approval acts on nothing; the step
        loop runs the same objects.
        """
        desk, client, gate, clock = self._desk, self._client, self._gate, self._clock
        read = self._read
        stepped = (
            StockSection(
                desk,
                client=client,
                number=read.number,
                stock=picks.stock,
                fractional=picks.fractional,
                trips_allowed=read.trips_allowed,
            ),
            OptionSection(
                desk,
                client=client,
                clock=clock,
                number=read.number,
                numbers=read.numbers,
                option=picks.option,
                xsp_pick=picks.xsp_pick,
                xsp=picks.xsp,
            ),
            SpreadSection(
                desk,
                client=client,
                gate=gate,
                clock=clock,
                legs=picks.spread_legs,
                multilegs=picks.multilegs,
            ),
            CryptoSection(desk, client=client, gate=gate, pair=picks.pair),
            CryptoTradingApiSection(desk, client=client, gate=gate, clock=clock, pair=picks.pair),
        )
        products = ProductSection(
            desk,
            client=client,
            number=read.number,
            steps=self._product_steps,
            contracts=self._arguments.product_contracts,
        )
        return _OrderSections(stepped, products)

    def _plans(self, orders: _OrderSections) -> list[Plan]:
        """Each chosen order step's plan, and each product row's, in table order.

        A section not chosen makes no read.
        """
        planners: dict[Step, Callable[[Step], Plan]] = {}
        for section in orders.stepped:
            planners.update(section.planners())
        plans: list[Plan] = []
        for step in STEPS:
            if step.section not in self._sections:
                continue
            if step.section is GateSection.PRODUCTS:
                plans += orders.products.plans(step)
            elif step in planners:
                plans.append(planners[step](step))
        return plans

    def _run_steps(self, orders: _OrderSections) -> None:
        # The other sections are built here, once the approval is typed, each on the desk. Each
        # gives its steps' runners, except the transfers: a transfer's end writes its reason line
        # after the step line and may stop or fail the run, which an outcome a runner returns
        # can't carry. The watchlist section stamps its list's name with the time it is built.
        desk, client, gate, clock = self._desk, self._client, self._gate, self._clock
        read = self._read
        sections = (
            RefreshSection(desk, client=client, gate=gate),
            *orders.stepped,
            WatchlistSection(desk, client=client, gate=gate, now=clock.now()),
        )
        runners: dict[Step, Callable[[Step], Outcome]] = {}
        for section in sections:
            runners.update(section.runners())
        transfers = TransferSection(
            desk,
            client=client,
            gate=gate,
            clock=clock,
            to=read.second,
            bank=read.bank,
            on_row=self._reach_row,
        )
        for index, step in enumerate(STEPS):
            self._reached = index + 1
            self._row = step
            if step is ACCOUNT_READS or step.section not in self._sections:
                continue
            self._arrive(step)
            if step.section is GateSection.PRODUCTS:
                if not self._run_rows(step, orders.products.rows(step)):
                    return
            elif transfers.runs(step):
                transfers.run_step(step)
            elif not self._run_step(step, runners[step]):
                return

    def _arrive(self, step: Step) -> None:
        """Note that the run is at ``step``, which a Ctrl-C's stop lines then name."""
        self._at = step.name

    def _reach_row(self, row: Step) -> None:
        """Note that the run is at ``row``, a row a section runs of the step reached."""
        self._row = row
        self._arrive(row)

    def _run_rows(self, step: Step, rows: Sequence[tuple[Step, Callable[[Step], Outcome]]]) -> bool:
        """Run each row of ``step`` until one ends the order section; write its line if it has none.

        Returns:
            ``False`` when a row ended the order section.
        """
        if not rows:
            self._desk.write([step_line(step.name, skipped(NO_PRODUCT_STEP))])
        return all(self._run_step(row, runner) for row, runner in rows)

    def _run_step(self, step: Step, runner: Callable[[Step], Outcome]) -> bool:
        """Run one step and write its line; ``False`` when the order section ended."""
        self._arrive(step)
        try:
            found = runner(step)
        except Skip as skip:
            found = skipped(skip.reason)
        except StepDeclined:
            found = DECLINED
        except RefusedStep as refused:
            self._desk.ledger.outcomes.append((step, Outcome(rejected(refused.exc), refused.ran)))
            self._desk.write_rejection(step, refused.exc)
            return not refused.ends_section
        self._desk.ledger.outcomes.append((step, found))
        self._desk.write([step_line(step.name, found)])
        return True

    def _read_account(self) -> str:
        """Read the gate account, its day trades and the listing; give the account reads' line.

        The line is written after the transfer checks, which stop the run before it.
        """
        name = ACCOUNT_READS.name
        accounts = self._desk.stopping(name, self._client.get_all_accounts)
        account = self._gate_account(accounts)
        if account.type not in {"cash", "margin"}:
            raise Stop(name, "unknown account type")
        number = account.account_number
        if number is None:
            raise Stop(name, NO_GATE_DEFAULT)
        listed = (other.account_number for other in accounts)
        numbers = (number, *(found for found in listed if found and found != number))
        labels = listing_labels(accounts)
        history = self._desk.stopping(
            name, lambda: self._client.get_day_trades(account_number=number)
        )
        count = day_trade_count(history)
        if count is None:
            raise Stop(name, "day trades not reported")
        self._account = AccountRead(
            number=number,
            type=account.type,
            level=account.effective_option_level,
            day_trades=count,
            numbers=numbers,
            others={other: labels[other] for other in numbers[1:]},
            accounts=accounts,
            second=second_account(accounts, number),
            bank=bank_default(accounts, number),
            trips_allowed=stock_round_trips_allowed(account.type, count),
        )
        read = self._account
        self._desk.set_account(number=number, type_=read.type, level=read.level, others=read.others)
        level = read.level or NO_OPTIONS_LEVEL
        return step_line(name, f"{account.type}, {level}, {count} day trades")

    def _read_transfers(self) -> None:
        """Read the transfer history and apply the daily stop, when the transfers section runs."""
        if GateSection.TRANSFERS in self._sections:
            self._history = self._read_history()
            self._check_internal_left(self._history)

    def _read_history(self) -> _HistoryRecords | _HistoryNotRead:
        """Read the transfer history for the daily stop and the confirmation screen."""
        return attempt(
            lambda: _HistoryRecords(self._client.get_unified_transfers()), _HistoryNotRead
        )

    def _check_internal_left(self, history: _HistoryRecords | _HistoryNotRead) -> None:
        """Stop the run when the internal transfer can't be known to have one left today.

        Without a second account the internal transfer only skips, so there is nothing to
        guard: the confirmation screen shows a failed read as ``not read``, as it does a failed
        bank transfers read. With one, a failed read stops the run, since the count can't be
        made, and so do :data:`INTERNAL_TRANSFERS_A_DAY` made today.
        """
        if not isinstance(self._read.second, SecondAccount):
            return
        if isinstance(history, _HistoryNotRead):
            raise Stop(ACCOUNT_READS.name, error_kind(history.error))
        window = day_window(self._clock.now())
        if internal_today(history.records, window) >= INTERNAL_TRANSFERS_A_DAY:
            raise Stop(ACCOUNT_READS.name, NO_INTERNAL_LEFT)

    def _gate_account(self, accounts: Sequence[Account]) -> Account:
        named = self._arguments.account_number
        if named is not None:
            found = [account for account in accounts if account.account_number == named]
            cause = "named account not listed"
        else:
            found = [account for account in accounts if account.is_default is True]
            cause = NO_GATE_DEFAULT
        if len(found) != 1:
            raise Stop(ACCOUNT_READS.name, cause)
        return found[0]

    def _pick(self) -> Picks:
        arguments, sections = self._arguments, self._sections
        stock = arguments.stock or DEFAULT_STOCK
        fractional = arguments.fractional_stock or DEFAULT_STOCK
        pair = arguments.crypto_pair or DEFAULT_CRYPTO_PAIR
        # The UTC date is never behind the market's, so the days-out floor holds there too.
        today = self._utc_today()
        shown: list[Pick] = []
        if GateSection.STOCK_ORDERS in sections:
            shown += [
                self._named_or(STOCK_ROLE, arguments.stock, "--stock", stock, STOCK_WHY),
                self._named_or(
                    FRACTIONAL_ROLE,
                    arguments.fractional_stock,
                    "--fractional-stock",
                    fractional,
                    STOCK_WHY,
                ),
            ]
        options = GateSection.OPTION_ORDERS in sections
        option = unusable(OPTION_ROLE, NOT_PICKED)
        if options:
            if arguments.option_id:
                option = given(OPTION_ROLE, arguments.option_id, "--option-id")
            else:
                option = pick_call(self._client, OPTION_ROLE, stock, today)
            shown.append(option)
        xsp: OptionInstrument | None
        if arguments.xsp_option_id:
            xsp = self._xsp_instrument(XSP_ROLE, arguments.xsp_option_id)
            xsp_pick = given(XSP_ROLE, arguments.xsp_option_id, "--xsp-option-id")
        else:
            xsp_pick = pick_call(self._client, XSP_ROLE, XSP_SYMBOL, today)
            xsp = xsp_pick.option
        shown.append(xsp_pick)
        spread_legs: dict[SpreadLegs, tuple[Pick, Pick]] = {}
        multilegs: dict[SpreadLegs, OptionTickSchedule | None] = {}
        if options and spreads_allowed(self._read.type, self._read.level):
            spread, xsp_multileg = self._pick_spread(xsp)
            spread_legs[SpreadLegs.XSP] = (xsp_pick, spread)
            if spread.value is not None:
                multilegs[SpreadLegs.XSP] = xsp_multileg
            spx = self._pick_spx(today)
            spread_legs[SpreadLegs.SPX] = spx.pair
            spread_legs[SpreadLegs.SCHEDULE] = spx.schedule
            multilegs[SpreadLegs.SPX] = spx.multileg
            multilegs[SpreadLegs.SCHEDULE] = spx.multileg
            shown += [spread, *spx.pair, *spx.schedule]
        if sections & {GateSection.CRYPTO, GateSection.CRYPTO_TRADING_API}:
            named = arguments.crypto_pair
            shown.append(self._named_or(PAIR_ROLE, named, "--crypto-pair", pair, PAIR_WHY))
        return Picks(
            stock=stock,
            fractional=fractional,
            pair=pair,
            option=option,
            xsp_pick=xsp_pick,
            xsp=xsp,
            spread_legs=spread_legs,
            multilegs=multilegs,
            shown=tuple(shown),
        )

    def _pick_spread(self, xsp: OptionInstrument | None) -> tuple[Pick, OptionTickSchedule | None]:
        """Pick the XSP spread's sold leg; with it, XSP's multi-leg schedule when it has a value."""
        named = self._arguments.xsp_spread_option_id
        if named:
            self._xsp_instrument(SPREAD_ROLE, named)
            spread = given(SPREAD_ROLE, named, "--xsp-spread-option-id")
        elif xsp is None:
            spread = unusable(SPREAD_ROLE, NO_XSP_OPTION)
        else:
            spread = pick_leg(self._client, SPREAD_ROLE, xsp)
        if spread.value is None:
            return spread, None
        return spread, chain_multileg(self._client, XSP_SYMBOL)

    def _pick_spx(self, today: datetime.date) -> SpxLegs:
        return pick_spx_legs(self._client, SPX_ROLES, SCHEDULE_ROLES, today)

    @staticmethod
    def _named_or(role: str, named: str | None, flag: str, value: str, why: str) -> Pick:
        return given(role, named, flag) if named else default(role, value, why)

    def _confirm(self, picks: Picks, plans: Sequence[Plan]) -> None:
        history = self._history
        transfers = None if history is None else self._todays_transfers(history)
        transfers_run = GateSection.TRANSFERS in self._sections
        internal_to = self._internal_to() if transfers_run else None
        bank_line = self._bank_default_shown() if transfers_run else None
        screen = confirmation_screen(
            Confirmation(
                account=self._desk.gate_account,
                option_level=self._read.level,
                account_named=self._arguments.account_number is not None,
                day_trades=self._read.day_trades,
                selection=self._arguments.selection,
                picks=picks.shown,
                transfers=transfers,
                internal_to=internal_to,
                bank_default=bank_line,
                round_trips=self._round_trips(),
                plans=plans,
            )
        )
        self._desk.check_terminal(CONFIRMATION)
        try:
            approved = self._gate.ask(screen)
        except UnclearableTerminal as error:
            # The first screen of every run: a terminal it can't clear stops the run there.
            raise Stop(CONFIRMATION.name, str(error)) from None
        if not approved:
            raise Stop(CONFIRMATION.name, CONFIRMATION_DECLINED)

    def _round_trips(self) -> int | None:
        """The round-trip budget the screen shows; ``None`` when the stock orders don't run."""
        return self._read.trips_allowed if GateSection.STOCK_ORDERS in self._sections else None

    def _utc_today(self) -> datetime.date:
        return datetime.datetime.fromtimestamp(self._clock.now(), datetime.UTC).date()

    def _todays_transfers(self, history: _HistoryRecords | _HistoryNotRead) -> str | None:
        if isinstance(history, _HistoryNotRead):
            return f"{NOT_READ}, {error_kind(history.error)}"
        window = day_window(self._clock.now())
        labels = listing_labels(self._read.accounts)
        return attempt(
            lambda: todays_transfers(
                self._client.get_bank_transfers(), history.records, labels, window
            ),
            lambda exc: f"{NOT_READ}, {error_kind(exc)}",
        )

    def _internal_to(self) -> str:
        found = self._read.second
        return f"none ({found.reason})" if isinstance(found, TransferSkip) else found.described

    def _bank_default_shown(self) -> str:
        found = self._read.bank
        if found is None:
            return f"the gate account ({DEFAULT_ACCOUNT}); {ROUTING_UNVERIFIED}"
        if isinstance(found, TransferSkip):
            return f"none ({found.reason}); {ROUTING_UNVERIFIED}"
        return f"{found.label} ({DEFAULT_ACCOUNT}); {ROUTING_UNVERIFIED}"

    def _xsp_instrument(self, role: str, option_id: str) -> OptionInstrument:

        def unread(exc: Exception) -> NoReturn:
            raise Stop(XSP_BUY.name, f"{role} read failed, {error_kind(exc)}") from None

        instrument = attempt(
            lambda: self._client.get_option_instrument_data_by_id(option_id), unread
        )
        if instrument.chain_symbol != XSP_SYMBOL:
            raise Stop(XSP_BUY.name, f"{role} is not an option on XSP")
        return instrument
