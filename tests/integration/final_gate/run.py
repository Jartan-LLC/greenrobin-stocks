"""The final-gate tool's run core: the steps of the table, every safeguard, decline and stop.

``run`` takes its collaborators (the client, the approval gate, which carries the owner's
input and the output stream, and a clock) and returns the exit code, so the offline tests
drive it on the harness client through the real gate. It reads the gate account and its day
trades first, then picks the instrument of each role the owner didn't name (``picks.py``) and
shows one confirmation screen (``confirmation.py``): any answer but the approval word stops the
run with nothing sent. Then it runs each step of the table in order, the read-only checks and
the steps of the sections its selection chose (``selection.py``). Before each order it takes every
safeguard on the values it will send; a refusal or a decline skips that step and the run goes
on, while Robinhood's surprises and the tool's own safety stops end the order section at once.
The steps that ask Robinhood whether it takes a form (a price with trailing zeros, the
quantity ``"1.0"``, a spread's net price off the legs' tick) take its 4xx refusal as their
answer: the step line and the reason line record it, and the run goes on.
A read-only option check places nothing: one that fails prints its failure and the run goes on.

Every read and order that takes an account number gets the gate account's, apart from the
account-filter check's one read naming a second account of the login, a GET. Each order this
run places is cancelled, or sold back, before the next step, and a cancel names only an id
this run recorded; a resting order is re-read first, so a fill is a round trip to unwind. An
order counts as possibly open from the moment its approval is typed. A step that fails, or a
chosen section whose every order step was skipped, fails the run with a closing line. The run
prints step lines, the approval screens (through the gate), the reason line after a rejection
Robinhood answered, each cancel's reply by its shape (``output.reply_shape``), and the closing
lists, by step name only.
"""

import datetime
import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, NoReturn, TypeVar

from greenrobin_stocks import (
    Account,
    Client,
    CryptoOrder,
    FullLoginRequiredError,
    OptionInstrument,
    OptionOrder,
    StockInstrument,
    StockOrder,
    StockPosition,
    TaxLot,
    UnknownSymbolError,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate import option_reads
from tests.integration.final_gate.confirmation import (
    CONFIRMATION_DECLINED,
    Confirmation,
    confirmation_screen,
    todays_transfers,
)
from tests.integration.final_gate.crypto import CryptoSection
from tests.integration.final_gate.crypto_trading_api import CryptoTradingApiSection
from tests.integration.final_gate.deposit import Transferred, run_deposit
from tests.integration.final_gate.gate import Armed, Declined, Gate
from tests.integration.final_gate.option_reads import Contract, contract_of
from tests.integration.final_gate.output import (
    DECLINED,
    FILLED,
    HELD,
    NOT_SENT,
    RESTED,
    GateAccount,
    Outcome,
    Ran,
    Screen,
    cancel_reply_line,
    closing_lines,
    error_kind,
    failed,
    rejected,
    rejection_lines,
    skipped,
    step_line,
    stop_lines,
)
from tests.integration.final_gate.picks import (
    DEFAULT_CRYPTO_PAIR,
    DEFAULT_STOCK,
    PAIR_WHY,
    STOCK_WHY,
    Pick,
    default,
    given,
    pick_call,
    pick_leg,
    pick_off_tick_pair,
    unusable,
)
from tests.integration.final_gate.products import ProductOrder, ProductStep
from tests.integration.final_gate.refresh_check import check_refresh, refused_outcome
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    STOCK_QUANTITY_STEP,
    TRAIL_PERCENT,
    FittingPosition,
    OrderState,
    PriceSide,
    Quote,
    Session,
    covers,
    day_trade_count,
    far_enough,
    fitting_lot,
    fitting_positions,
    is_refusal,
    most_by_dollar,
    most_limit,
    most_market_buy,
    most_option,
    off_tick_spread_price,
    option_price,
    order_state,
    sent_nothing,
    session_open,
    settled_cash,
    spread_price,
    spread_quote,
    step_price,
    stock_price,
    stock_round_trips_allowed,
    tradable_stock,
    with_trailing_zeros,
)
from tests.integration.final_gate.selection import EVERY_SECTION, Selection, in_order
from tests.integration.final_gate.steps import (
    ACCOUNT_READS,
    CONFIRMATION,
    DEPOSIT,
    EQUITY_OPTION_BUY,
    EXTENDED_HOURS_LIMIT_BUY,
    FRACTIONAL_ROUND_TRIP,
    GATE_SECTIONS,
    INDEX_CHAIN,
    LIMIT_BUY,
    LIMIT_BUY_TRAILING_ZEROS,
    LIMIT_SELL,
    OPTION_FINDER,
    OPTION_MARKET_DATA,
    OPTION_ORDER_FILTER,
    PENNY_ROUND_TRIP,
    REFRESH_AFTER_401,
    STEPS,
    STOP_LIMIT_BUY,
    STOP_LOSS_SELL,
    TAX_LOT_SELL,
    TRAILING_STOP_SELL,
    WITHDRAWAL,
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_DEBIT_SPREAD,
    XSP_OFF_TICK_SPREAD,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    GateSection,
    Section,
    Step,
)
from tests.integration.final_gate.watchlists import WatchlistSection
from tests.integration.final_gate.withdrawal import run_withdrawal
from tests.integration.live_login import SETUP_MESSAGE

STOP_EXIT: Final = 1
"""The exit code of a run that stopped, or ended with a round trip unfinished or a failure."""

FAILED_STEP: Final = "failed: "
"""The start of the closing line naming a step that failed, which fails the run."""

EVERY_STEP_SKIPPED: Final = "every order step skipped in "
"""The start of the closing line naming a chosen section that placed nothing, with each
step's reason; it fails the run."""

POLL_SECONDS: Final = 2
CANCEL_WAIT_SECONDS: Final = 60
FILL_WAIT_SECONDS: Final = 120
MARKET: Final = "XNYS"
"""The market whose hours decide whether a step's session is open."""

OUTSIDE_SESSION: Final = "outside its session"
CASH_SHORT: Final = "settled cash short"
NO_POSITION: Final = "no held position fits"
NO_LOT: Final = "no open lot (the chosen-lot sell of #73 stays proven offline)"
XSP_HELD_BACK: Final = "round trip unfinished or order open"
XSP_SYMBOL: Final = "XSP"
NO_PRODUCT_STEP: Final = "no product step"
NOT_ENABLED: Final = "product not enabled"
NO_CONTRACT: Final = "no contract named"
XSP_INCOMPLETE: Final = "XSP option's contract incomplete"
REJECTED: Final = "rejected"
NOT_PICKED: Final = "not picked"
NO_XSP_OPTION: Final = "no XSP option"
NOT_READ: Final = "not read"

STOCK_ROLE: Final = "resting and penny stock"
FRACTIONAL_ROLE: Final = "fractional stock"
OPTION_ROLE: Final = "equity option"
XSP_ROLE: Final = "XSP option"
SPREAD_ROLE: Final = "XSP spread option"
OFF_TICK_ROLES: Final = ("XSP off-tick spread bought leg", "XSP off-tick spread sold leg")
PAIR_ROLE: Final = "crypto pair"

_ONE: Final = Decimal(1)
_SENT_NOTHING: Final = frozenset({Ran.SKIPPED, Ran.RULED_OUT})
"""The steps that count toward a chosen section that sent nothing; a decline is the owner's
answer and doesn't."""
_UNPROVEN: Final = frozenset({Ran.SKIPPED, Ran.DECLINED, Ran.UNCONFIRMED})
"""The steps that keep the passing tag in place; the crypto steps the account's kind rules
out don't, since with a crypto account the crypto orders run and without one the
no-crypto-account check does."""
_ROUND_TRIPS: Final = (PENNY_ROUND_TRIP, FRACTIONAL_ROUND_TRIP)

_T = TypeVar("_T")
_Order = StockOrder | OptionOrder | CryptoOrder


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
        not_run: The steps of the chosen sections that ran nothing past their checks, in run
            order: each skipped, held or declined, except the crypto steps the account's kind
            rules out, each transfer left unconfirmed, and each the run never reached because
            its section ended early. A pass with any of them leaves the passing tag where it
            is.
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
        0 when the run went through, the XSP buy limit's 4xx rejection included; :data:`STOP_EXIT`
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


class _Skip(Exception):  # noqa: N818 -- a refusal by the tool, caught in the run
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _StepDeclined(Exception):  # noqa: N818 -- the owner's decline, caught in the run
    pass


class _Stop(Exception):  # noqa: N818 -- the end of the order section, caught in the run
    def __init__(self, step: str, cause: str) -> None:
        super().__init__(cause)
        self.step = step
        self.cause = cause


class _SectionEnd(Exception):  # noqa: N818 -- the XSP buy limit's rejection, the expected result
    pass


class _Refused(Exception):  # noqa: N818 -- Robinhood's refusal, the answer a step asks for
    def __init__(self, exc: BaseException) -> None:
        super().__init__(type(exc).__name__)
        self.exc = exc


class _OnRefusal(enum.Enum):
    """What Robinhood's 4xx refusal of an order means for the run."""

    STOPS = "stops"
    """A surprise: the order section ends at once."""
    ENDS_SECTION = "ends section"
    """The XSP buy limit's expected result: the run's last order, and it exits 0."""
    IS_ANSWER = "is answer"
    """The step asked whether Robinhood takes a form: the run goes on."""


@dataclass(frozen=True)
class _OrderKind:
    cancel: Callable[[str], object]
    reread: Callable[[str], _Order]


def _filled_quantity(order: _Order) -> Decimal | None:
    if isinstance(order, OptionOrder):
        return order.processed_quantity
    return order.cumulative_quantity


def _state(order: _Order) -> OrderState:
    return order_state(order.state, _filled_quantity(order))


def _same(state: OrderState) -> OrderState:
    return state


def _outcome(found: str | Outcome) -> Outcome:
    """A step's outcome; bare words are the outcome of a step that ran."""
    return found if isinstance(found, Outcome) else Outcome(found)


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
        self._stdin = gate.stdin
        self._stdout = gate.stdout
        self._clock = clock
        self._number = ""
        self._numbers: tuple[str, ...] = ()
        self._others: tuple[str, ...] = ()
        self._type = ""
        self._day_trades = 0
        self._stock = arguments.stock or DEFAULT_STOCK
        self._fractional = arguments.fractional_stock or DEFAULT_STOCK
        self._pair = arguments.crypto_pair or DEFAULT_CRYPTO_PAIR
        self._option = unusable(OPTION_ROLE, NOT_PICKED)
        self._xsp_pick = unusable(XSP_ROLE, NOT_PICKED)
        self._spread = unusable(SPREAD_ROLE, NOT_PICKED)
        self._off_tick_bought = unusable(OFF_TICK_ROLES[0], NOT_PICKED)
        self._off_tick_sold = unusable(OFF_TICK_ROLES[1], NOT_PICKED)
        self._xsp: OptionInstrument | None = None
        self._passed_over: set[str] = set()
        self._sections = arguments.selection.sections
        self._trips_allowed = 0
        self._terminal_checked = False
        self._at = ACCOUNT_READS.name
        self._still_open: list[str] = []
        self._unfinished: list[str] = []
        self._failures: list[str] = []
        self._outcomes: list[tuple[Step, Outcome]] = []
        self._reached = 0
        self._stock_orders = _OrderKind(client.cancel_stock_order, client.get_stock_order_info)
        self._option_orders = _OrderKind(client.cancel_option_order, client.get_option_order_info)
        self._runners: dict[Step, Callable[[Step], str | Outcome]] = {
            REFRESH_AFTER_401: self._refresh_after_401,
            LIMIT_BUY: self._limit_buy,
            LIMIT_BUY_TRAILING_ZEROS: self._limit_buy_trailing_zeros,
            LIMIT_SELL: self._limit_sell,
            STOP_LOSS_SELL: self._stop_loss_sell,
            STOP_LIMIT_BUY: self._stop_limit_buy,
            TRAILING_STOP_SELL: self._trailing_stop_sell,
            EXTENDED_HOURS_LIMIT_BUY: self._extended_hours_buy,
            TAX_LOT_SELL: self._tax_lot_sell,
            EQUITY_OPTION_BUY: self._equity_option_buy,
            PENNY_ROUND_TRIP: self._penny_round_trip,
            FRACTIONAL_ROUND_TRIP: self._fractional_round_trip,
            OPTION_MARKET_DATA: self._market_data_batches,
            OPTION_FINDER: self._finder_by_strike,
            INDEX_CHAIN: self._index_chain,
            OPTION_ORDER_FILTER: self._order_account_filter,
            XSP_BUY: self._xsp_buy,
            XSP_CONTRACT_BUY: self._xsp_contract_buy,
            XSP_QUANTITY_BUY: self._xsp_quantity_buy,
            XSP_STOP_LIMIT_BUY: self._xsp_stop_limit_buy,
            XSP_DEBIT_SPREAD: self._xsp_debit_spread,
            XSP_OFF_TICK_SPREAD: self._xsp_off_tick_spread,
        }
        crypto = CryptoSection(self, client=client, gate=gate, pair=self._pair)
        self._runners.update(crypto.runners())
        api = CryptoTradingApiSection(self, client=client, gate=gate, clock=clock, pair=self._pair)
        self._runners.update(api.runners())
        watchlists = WatchlistSection(self, client=client, gate=gate, now=clock.now())
        self._runners.update(watchlists.runners())

    def run(self) -> int:
        try:
            self._read_account()
            self._confirm(self._pick())
            self._run_steps()
        except _Stop as stop:
            self._write(
                stop_lines(
                    stop.step,
                    stop.cause,
                    still_open=self._still_open,
                    unfinished=self._unfinished,
                )
            )
            return STOP_EXIT
        except FullLoginRequiredError:
            self._write([SETUP_MESSAGE, *closing_lines(self._still_open, self._unfinished)])
            return STOP_EXIT
        except BaseException as exc:
            # A Ctrl-C during a wait comes while a real order rests: the owner needs the lists.
            self._write(
                stop_lines(
                    self._at,
                    type(exc).__name__,
                    still_open=self._still_open,
                    unfinished=self._unfinished,
                )
            )
            raise
        self._failures += self._sections_that_sent_nothing()
        self._write([*closing_lines(self._still_open, self._unfinished), *self._failures])
        return STOP_EXIT if self._unfinished or self._failures else 0

    def _sections_that_sent_nothing(self) -> list[str]:
        lines: list[str] = []
        for section in in_order(self._arguments.selection.chosen):
            found = [
                (step, outcome)
                for step, outcome in self._outcomes
                if GATE_SECTIONS[step.section] is section
            ]
            if found and all(outcome.ran in _SENT_NOTHING for _, outcome in found):
                reasons = "; ".join(step_line(step.name, outcome) for step, outcome in found)
                lines.append(f"{EVERY_STEP_SKIPPED}{section.value}: {reasons}")
        return lines

    def not_run(self) -> tuple[str, ...]:
        unrun = [step for step, outcome in self._outcomes if outcome.ran in _UNPROVEN]
        unrun += STEPS[self._reached :]
        chosen = self._arguments.selection.chosen
        return tuple(step.name for step in unrun if GATE_SECTIONS[step.section] in chosen)

    def _run_steps(self) -> None:
        for index, step in enumerate(STEPS):
            self._reached = index + 1
            if step is ACCOUNT_READS or GATE_SECTIONS[step.section] not in self._sections:
                continue
            self._at = step.name
            if step.section is Section.PRODUCT:
                self._run_products(step)
            elif step is DEPOSIT:
                self._run_deposit(step)
            elif step is WITHDRAWAL:
                self._run_withdrawal(step)
            elif not self._run_step(step, self._runners[step]):
                return

    def _run_step(self, step: Step, runner: Callable[[Step], str | Outcome]) -> bool:
        """Run one step and write its line; ``False`` when the order section ended."""
        self._at = step.name
        try:
            found = runner(step)
        except _Skip as skip:
            found = skipped(skip.reason)
        except _StepDeclined:
            found = DECLINED
        except _SectionEnd:
            self._outcomes.append((step, Outcome(REJECTED)))
            return False
        except _Refused as refused:
            self._outcomes.append((step, Outcome(rejected(refused.exc))))
            self._write_rejection(step, refused.exc)
            return True
        outcome = _outcome(found)
        self._outcomes.append((step, outcome))
        self._write([step_line(step.name, outcome)])
        return True

    def _write(self, lines: Sequence[str]) -> None:
        self._stdout.write("".join(f"{line}\n" for line in lines))
        self._stdout.flush()

    def _read_account(self) -> None:
        name = ACCOUNT_READS.name
        accounts = self._stopping(name, self._client.get_all_accounts)
        account = self._gate_account(accounts)
        if account.type not in {"cash", "margin"}:
            raise _Stop(name, "unknown account type")
        number = account.account_number
        if number is None:
            raise _Stop(name, "no single default account")
        history = self._stopping(name, lambda: self._client.get_day_trades(account_number=number))
        count = day_trade_count(history)
        if count is None:
            raise _Stop(name, "day trades not reported")
        self._number, self._type, self._day_trades = number, account.type, count
        listed = (other.account_number for other in accounts)
        self._numbers = (number, *(found for found in listed if found and found != number))
        self._others = self._numbers[1:]
        self._trips_allowed = stock_round_trips_allowed(account.type, count)
        self._write([step_line(name, f"{account.type}, {count} day trades")])

    def _gate_account(self, accounts: Sequence[Account]) -> Account:
        named = self._arguments.account_number
        if named is not None:
            found = [account for account in accounts if account.account_number == named]
            cause = "named account not listed"
        else:
            found = [account for account in accounts if account.is_default is True]
            cause = "no single default account"
        if len(found) != 1:
            raise _Stop(ACCOUNT_READS.name, cause)
        return found[0]

    def _pick(self) -> list[Pick]:
        arguments, sections = self._arguments, self._sections
        # The UTC date is never behind the market's, so the days-out floor holds there too.
        today = self._utc_today()
        picks: list[Pick] = []
        if GateSection.STOCK_ORDERS in sections:
            picks += [
                self._named_or(STOCK_ROLE, arguments.stock, "--stock", self._stock, STOCK_WHY),
                self._named_or(
                    FRACTIONAL_ROLE,
                    arguments.fractional_stock,
                    "--fractional-stock",
                    self._fractional,
                    STOCK_WHY,
                ),
            ]
        options = GateSection.OPTION_ORDERS in sections
        if options:
            if arguments.option_id:
                self._option = given(OPTION_ROLE, arguments.option_id, "--option-id")
            else:
                self._option = pick_call(self._client, OPTION_ROLE, self._stock, today)
            picks.append(self._option)
        if arguments.xsp_option_id:
            self._xsp = self._xsp_instrument(XSP_ROLE, arguments.xsp_option_id)
            self._xsp_pick = given(XSP_ROLE, arguments.xsp_option_id, "--xsp-option-id")
        else:
            self._xsp_pick = pick_call(self._client, XSP_ROLE, XSP_SYMBOL, today)
            self._xsp = self._xsp_pick.option
        picks.append(self._xsp_pick)
        if options:
            picks.append(self._pick_spread())
            picks += self._pick_off_tick()
        if sections & {GateSection.CRYPTO, GateSection.CRYPTO_TRADING_API}:
            pair = arguments.crypto_pair
            picks.append(self._named_or(PAIR_ROLE, pair, "--crypto-pair", self._pair, PAIR_WHY))
        return picks

    def _pick_spread(self) -> Pick:
        named = self._arguments.xsp_spread_option_id
        if named:
            self._xsp_instrument(SPREAD_ROLE, named)
            self._spread = given(SPREAD_ROLE, named, "--xsp-spread-option-id")
        elif self._xsp is None:
            self._spread = unusable(SPREAD_ROLE, NO_XSP_OPTION)
        else:
            self._spread = pick_leg(self._client, SPREAD_ROLE, self._xsp)
        return self._spread

    def _pick_off_tick(self) -> list[Pick]:
        if self._xsp is None:
            pair = tuple(unusable(role, NO_XSP_OPTION) for role in OFF_TICK_ROLES)
        else:
            pair = pick_off_tick_pair(self._client, OFF_TICK_ROLES, self._xsp)
        self._off_tick_bought, self._off_tick_sold = pair
        return list(pair)

    @staticmethod
    def _named_or(role: str, named: str | None, flag: str, value: str, why: str) -> Pick:
        return given(role, named, flag) if named else default(role, value, why)

    def _confirm(self, picks: Sequence[Pick]) -> None:
        selected = GateSection.TRANSFERS in self._sections
        transfers = self._todays_transfers() if selected else None
        screen = confirmation_screen(
            Confirmation(
                self._type,
                self._number,
                self._arguments.account_number is not None,
                self._day_trades,
                self._arguments.selection,
                picks,
                transfers,
                others=self._others,
            )
        )
        self.check_terminal(CONFIRMATION)
        if not self._gate.ask(screen):
            raise _Stop(CONFIRMATION.name, CONFIRMATION_DECLINED)

    def _utc_today(self) -> datetime.date:
        return datetime.datetime.fromtimestamp(self._clock.now(), datetime.UTC).date()

    def _todays_transfers(self) -> str | None:
        today = self._utc_today()
        try:
            return todays_transfers(self._client.get_bank_transfers(), today)
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            return f"{NOT_READ}, {error_kind(exc)}"

    def _xsp_instrument(self, role: str, option_id: str) -> OptionInstrument:
        try:
            instrument = self._client.get_option_instrument_data_by_id(option_id)
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            raise _Stop(XSP_BUY.name, f"{role} read failed, {error_kind(exc)}") from None
        if instrument.chain_symbol != XSP_SYMBOL:
            raise _Stop(XSP_BUY.name, f"{role} is not an option on XSP")
        return instrument

    def _stopping(self, step: str, read: Callable[[], _T]) -> _T:
        try:
            return read()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            raise _Stop(step, error_kind(exc)) from None

    # The safeguards: each refusal skips the step with its reason, except a non-terminal
    # input, which stops the run.

    def skip_unless_read(self, fetch: Callable[[], _T], what: str) -> _T:
        try:
            return fetch()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            raise _Skip(f"{what} not read, {error_kind(exc)}") from None

    def _check_session(self, step: Step) -> None:
        if step.session is Session.NONE:
            return
        hours = self.skip_unless_read(
            lambda: self._client.get_market_today_hours(MARKET), "market hours"
        )
        if not session_open(hours, step.session, self._clock.now()):
            raise _Skip(OUTSIDE_SESSION)

    def _stock_quote(self, symbol: str) -> tuple[Quote, Decimal | None]:
        found = self.skip_unless_read(
            lambda: self._client.get_instruments_by_symbols(symbol), "stock instrument"
        )
        instrument = found[0] if found else None
        if not isinstance(instrument, StockInstrument):
            raise _Skip(NO_QUOTE)
        quote = self.skip_unless_read(
            lambda: self._client.get_stock_quote_by_symbol(symbol), "stock quote"
        )
        # A stock order's body carries both, so the library raises before sending without one.
        if quote.bid_price is None or quote.ask_price is None:
            raise _Skip(NO_QUOTE)
        return Quote(quote.bid_price, quote.ask_price), instrument.min_tick_size

    def _far_stock_price(self, side: PriceSide, symbol: str) -> Decimal:
        quote, tick = self._stock_quote(symbol)
        return self._far_price(side, quote, tick)

    def _far_price(self, side: PriceSide, quote: Quote, tick: Decimal | None) -> Decimal:
        price = stock_price(side, quote, tick)
        if isinstance(price, str):
            raise _Skip(price)
        self.check_far(side, price, quote)
        return price

    def check_far(self, side: PriceSide, price: Decimal, quote: Quote) -> None:
        refusal = far_enough(side, price, quote)
        if refusal is not None:
            raise _Skip(refusal)

    def check_cash(self, most: Decimal) -> None:
        try:
            account = self._client.load_account_profile(account_number=self._number)
        except FullLoginRequiredError:
            raise
        except Exception:
            settled = None
        else:
            settled = settled_cash(account)
        if not covers(most, settled):
            raise _Skip(CASH_SHORT)

    def _positions(self) -> list[StockPosition]:
        return self.skip_unless_read(
            lambda: self._client.get_open_stock_positions(account_number=self._number),
            "positions",
        )

    def _held_stock(self) -> tuple[str, Quote, Decimal | None]:
        """The first held position a sell keeps: its symbol, its quote read now, its tick."""
        fitting = list(fitting_positions(self._positions()))
        for held in fitting:
            sellable = self._sellable(held)
            if sellable is not None:
                return sellable
        raise _Skip(
            f"{NO_POSITION} ({len(fitting)} with a whole share available for sells, none kept)"
        )

    def _sellable(self, held: FittingPosition) -> tuple[str, Quote, Decimal | None] | None:
        """The position's symbol, quote and tick when a sell keeps it; ``None`` to pass it over.

        A position is passed over for what its reads show of it; a read that fails for any
        other reason skips the step.
        """
        symbol = held.symbol
        found = self._tradable(symbol)
        if found is None:
            return None
        quote = self._held_quote(symbol)
        if quote is None or quote.bid is None or quote.ask is None:
            return None
        return symbol, quote, found.min_tick_size

    def _tradable(self, symbol: str) -> StockInstrument | None:
        """The symbol's instrument when it is ``tradable``; ``None`` to pass the position over.

        A failed read skips the step.
        """
        # Only a symbol passed over by its instrument is remembered, so a delisted position
        # isn't looked up again at every sell; a tradable one is looked up in each step, as its
        # quote is read.
        if symbol in self._passed_over:
            return None
        found = self.skip_unless_read(
            lambda: self._client.get_instruments_by_symbols(symbol), "stock instrument"
        )
        instrument = tradable_stock(found[0] if found else None)
        if instrument is None:
            self._passed_over.add(symbol)
        return instrument

    def _held_quote(self, symbol: str) -> Quote | None:
        """The symbol's quote; ``None`` to pass the position over when its symbol is unknown.

        Any other failed read skips the step.
        """
        try:
            quote = self._client.get_stock_quote_by_symbol(symbol)
        except UnknownSymbolError:
            return None
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            raise _Skip(f"stock quote not read, {error_kind(exc)}") from None
        return Quote(quote.bid_price, quote.ask_price)

    def check_terminal(self, step: Step) -> None:
        if self._terminal_checked:
            return
        self._terminal_checked = True
        if not self._stdin.isatty():
            raise _Stop(step.name, "input is not a terminal")

    def _gate_account_value(self) -> GateAccount:
        return GateAccount(self._number, self._type, self._others)

    def _screen(self, step: Step, most: Decimal | None, *, cancel_at_once: bool) -> Screen:
        return Screen(
            step.name, self._type, self._number, most, cancel_at_once, others=self._others
        )

    def _place(
        self,
        step: Step,
        screen: Screen,
        place: Callable[[], _Order | None],
        *,
        on_refusal: _OnRefusal = _OnRefusal.STOPS,
    ) -> _Order:
        order = self._send(step, screen, place, on_refusal=on_refusal)
        if order is None:
            raise _Stop(step.name, "order answer without a body")
        if order.id is None:
            raise _Stop(step.name, "order answer without an id")
        return order

    def _send(
        self,
        step: Step,
        screen: Screen,
        place: Callable[[], _T],
        *,
        on_refusal: _OnRefusal = _OnRefusal.STOPS,
    ) -> _T:
        self.check_terminal(step)
        window: Armed | None = None
        try:
            # From the typed approval on, the order may go out whatever happens next.
            with self._gate.armed(screen, on_approve=lambda: self.mark_open(step)) as window:
                answer = place()
        except Declined:
            raise _StepDeclined from None
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            if on_refusal is _OnRefusal.IS_ANSWER and is_refusal(exc):
                self.mark_closed(step)
                raise _Refused(exc) from None
            if on_refusal is _OnRefusal.ENDS_SECTION and is_refusal(exc):
                self.mark_closed(step)
                self._write_rejection(step, exc)
                raise _SectionEnd from None
            raise self._record_failure(
                step,
                exc,
                possibly_open=window is not None
                and window.approved is not None
                and not sent_nothing(exc),
            ) from None
        except BaseException:
            if window is None or window.approved is None:
                self._write([step_line(step.name, NOT_SENT)])
            raise
        self.mark_open(step)
        return answer

    def _write_rejection(self, step: Step, exc: BaseException) -> None:
        self._write(rejection_lines(step.name, exc, self._number, self._others))

    def _record_failure(self, step: Step, exc: BaseException, *, possibly_open: bool) -> _Stop:
        self._write_rejection(step, exc)
        if possibly_open:
            self.mark_open(step)
        else:
            self.mark_closed(step)
        return _Stop(step.name, error_kind(exc))

    def mark_open(self, step: Step) -> None:
        if step.name not in self._still_open:
            self._still_open.append(step.name)

    def mark_closed(self, step: Step) -> None:
        if step.name in self._still_open:
            self._still_open.remove(step.name)

    def _mark_unfinished(self, step: Step) -> None:
        if step.name not in self._unfinished:
            self._unfinished.append(step.name)

    def _mark_finished(self, step: Step) -> None:
        if step.name in self._unfinished:
            self._unfinished.remove(step.name)

    def _record_surprise(self, step: Step, state: OrderState, *, waited: bool = False) -> _Stop:
        filled = state in {OrderState.FILLED, OrderState.PARTLY_FILLED}
        if filled:
            self._mark_unfinished(step)
        if state in {OrderState.FILLED, OrderState.CANCELLED, OrderState.ENDED}:
            self.mark_closed(step)
        cause = f"{state.value} when its wait ended" if waited else state.value
        return _Stop(step.name, cause)

    def _rest(
        self,
        step: Step,
        most: Decimal | None,
        place: Callable[[], _Order | None],
        kind: _OrderKind,
        *,
        on_refusal: _OnRefusal = _OnRefusal.STOPS,
    ) -> str:
        screen = self._screen(step, most, cancel_at_once=True)
        order = self._place(step, screen, place, on_refusal=on_refusal)
        state = _state(order)
        if state is not OrderState.OPEN:
            raise self._record_surprise(step, state)
        order_id = self._required(order.id)
        return self._cancel(
            step,
            order_id,
            lambda: _state(kind.reread(order_id)),
            lambda: kind.cancel(order_id),
            lambda: self._wait_for(step, order_id, kind, OrderState.CANCELLED, CANCEL_WAIT_SECONDS),
        )

    def _cancel(
        self,
        step: Step,
        order_id: str,
        state: Callable[[], OrderState],
        cancel: Callable[[], object],
        confirm: Callable[[], object],
    ) -> str:
        # Re-read first: an order that filled meanwhile is a position to unwind, not an
        # order to cancel, and its cancel would fail as if the order were still open.
        current = self._stopping(step.name, state)
        if current is not OrderState.OPEN:
            raise self._record_surprise(step, current)
        try:
            with self._gate.cancelling(order_id):
                reply = cancel()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            raise self._record_failure(step, exc, possibly_open=True) from None
        self._write([cancel_reply_line(step.name, reply)])
        confirm()
        self.mark_closed(step)
        return RESTED

    def _wait_for(
        self, step: Step, order_id: str, kind: _OrderKind, wanted: OrderState, seconds: int
    ) -> _Order:
        return self._await(step, lambda: kind.reread(order_id), _state, wanted, seconds)

    def _await(
        self,
        step: Step,
        read: Callable[[], _T],
        state_of: Callable[[_T], OrderState],
        wanted: OrderState,
        seconds: int,
    ) -> _T:
        deadline = self._clock.now() + seconds
        while True:
            try:
                answer = read()
            except FullLoginRequiredError:
                raise
            except Exception as exc:
                raise _Stop(step.name, error_kind(exc)) from None
            state = state_of(answer)
            if state is wanted:
                return answer
            waiting = state is OrderState.OPEN or (
                wanted is OrderState.FILLED and state is OrderState.PARTLY_FILLED
            )
            if not waiting:
                raise self._record_surprise(step, state)
            if self._clock.now() >= deadline:
                raise self._record_surprise(step, state, waited=True)
            self._clock.sleep(POLL_SECONDS)

    def _limit_buy(self, step: Step) -> str:
        return self._far_limit_buy(step, lambda price: price)

    def _limit_buy_trailing_zeros(self, step: Step) -> str:
        return self._far_limit_buy(step, with_trailing_zeros, on_refusal=_OnRefusal.IS_ANSWER)

    def _far_limit_buy(
        self,
        step: Step,
        written: Callable[[Decimal], Decimal | str],
        *,
        on_refusal: _OnRefusal = _OnRefusal.STOPS,
    ) -> str:
        symbol = self._stock
        price = self._far_stock_price(PriceSide.BELOW, symbol)
        most = most_limit(price, _ONE)
        self.check_cash(most)
        sent = written(price)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_limit(symbol, 1, sent, account_number=self._number),
            self._stock_orders,
            on_refusal=on_refusal,
        )

    def _limit_sell(self, step: Step) -> str:
        symbol, quote, tick = self._held_stock()
        price = self._far_price(PriceSide.ABOVE, quote, tick)
        return self._rest(
            step,
            None,
            lambda: self._client.order_sell_limit(symbol, 1, price, account_number=self._number),
            self._stock_orders,
        )

    def _stop_loss_sell(self, step: Step) -> str:
        symbol, quote, tick = self._held_stock()
        price = self._far_price(PriceSide.BELOW, quote, tick)
        return self._rest(
            step,
            None,
            lambda: self._client.order_sell_stop_loss(
                symbol, 1, price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _stop_limit_buy(self, step: Step) -> str:
        symbol = self._stock
        price = self._far_stock_price(PriceSide.ABOVE, symbol)
        most = most_limit(price, _ONE)
        self.check_cash(most)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_stop_limit(
                symbol, 1, price, price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _trailing_stop_sell(self, step: Step) -> str:
        symbol, _, _ = self._held_stock()
        return self._rest(
            step,
            None,
            lambda: self._client.order_sell_trailing_stop(
                symbol, 1, TRAIL_PERCENT, trail_type="percentage", account_number=self._number
            ),
            self._stock_orders,
        )

    def _extended_hours_buy(self, step: Step) -> str:
        symbol = self._stock
        self._check_session(step)
        price = self._far_stock_price(PriceSide.BELOW, symbol)
        most = most_limit(price, _ONE)
        self.check_cash(most)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_limit(
                symbol, 1, price, account_number=self._number, market_hours="extended_hours"
            ),
            self._stock_orders,
        )

    def _tax_lot_sell(self, step: Step) -> str:
        symbol, lot, quote, tick = self._open_lot()
        chosen = [{"open_lot_id": lot.open_lot_id, "quantity": lot.quantity_available}]
        price = self._far_price(PriceSide.ABOVE, quote, tick)
        return self._rest(
            step,
            None,
            lambda: self._client.order_sell_tax_lot(
                symbol, chosen, limit_price=price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _open_lot(self) -> tuple[str, TaxLot, Quote, Decimal | None]:
        for held in fitting_positions(self._positions()):
            sellable = self._sellable(held)
            if sellable is None:
                continue
            symbol, quote, tick = sellable
            lot = fitting_lot(self._lots(symbol), held.available)
            if lot is not None:
                return symbol, lot, quote, tick
        raise _Skip(NO_LOT)

    def _lots(self, symbol: str) -> list[TaxLot]:
        return self.skip_unless_read(
            lambda: self._client.get_tax_lots(symbol, account_number=self._number), "tax lots"
        )

    def _equity_option_buy(self, step: Step) -> str:
        return self._option_buy(step, self._usable(self._option))

    def _xsp_buy(self, step: Step) -> str:
        option_id = self._xsp_ready()
        return self._option_buy(step, option_id, on_refusal=_OnRefusal.ENDS_SECTION)

    def _option_buy(
        self, step: Step, option_id: str, *, on_refusal: _OnRefusal = _OnRefusal.STOPS
    ) -> str:
        price, most = self._far_option_order(step, option_id, PriceSide.BELOW)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_option_limit_by_id(
                option_id, 1, "open", "debit", price, account_number=self._number
            ),
            self._option_orders,
            on_refusal=on_refusal,
        )

    # The XSP orders after the first. Once the first is taken, index options are enabled, so a
    # later one's 4xx refusal stops the run, except for the "1.0" quantity buy and the spread
    # off the tick: they ask whether Robinhood takes a form, and the refusal is the answer.

    def _xsp_contract_buy(self, step: Step) -> str:
        return self._xsp_buy_by_contract(step, 1)

    def _xsp_quantity_buy(self, step: Step) -> str:
        # A whole quantity written with a decimal point, which the library sends as written.
        return self._xsp_buy_by_contract(step, "1.0", on_refusal=_OnRefusal.IS_ANSWER)

    def _xsp_buy_by_contract(
        self, step: Step, quantity: int | str, *, on_refusal: _OnRefusal = _OnRefusal.STOPS
    ) -> str:
        option_id = self._xsp_ready()
        contract = self._xsp_contract()
        price, most = self._far_option_order(step, option_id, PriceSide.BELOW)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_option_limit(
                contract.symbol,
                quantity,
                "open",
                "debit",
                price,
                expiration_date=contract.expiration_date,
                strike=contract.strike,
                option_type=contract.option_type,
                account_number=self._number,
            ),
            self._option_orders,
            on_refusal=on_refusal,
        )

    def _xsp_stop_limit_buy(self, step: Step) -> str:
        option_id = self._xsp_ready()
        contract = self._xsp_contract()
        # As the stock stop-limit buy: the limit equals the stop, far above the ask.
        stop, most = self._far_option_order(step, option_id, PriceSide.ABOVE)
        return self._rest(
            step,
            most,
            lambda: self._client.order_buy_option_stop_limit(
                contract.symbol,
                1,
                "open",
                "debit",
                stop,
                stop,
                expiration_date=contract.expiration_date,
                strike=contract.strike,
                option_type=contract.option_type,
                account_number=self._number,
            ),
            self._option_orders,
        )

    def _xsp_debit_spread(self, step: Step) -> str:
        leg_ids = self._xsp_ready(), self._usable(self._spread)
        return self._spread_order(step, leg_ids, lambda quote, _bought, _sold: spread_price(quote))

    def _xsp_off_tick_spread(self, step: Step) -> str:
        self._xsp_ready()
        leg_ids = self._usable(self._off_tick_bought), self._usable(self._off_tick_sold)
        return self._spread_order(
            step,
            leg_ids,
            lambda quote, bought, sold: off_tick_spread_price(
                quote, bought.min_ticks, sold.min_ticks
            ),
            on_refusal=_OnRefusal.IS_ANSWER,
        )

    def _spread_order(
        self,
        step: Step,
        leg_ids: tuple[str, str],
        net_price: Callable[[Quote, OptionInstrument, OptionInstrument], Decimal | str],
        *,
        on_refusal: _OnRefusal = _OnRefusal.STOPS,
    ) -> str:
        bought_id, sold_id = leg_ids
        self._check_session(step)
        bought, bought_quote = self._option_quote(bought_id)
        sold, sold_quote = self._option_quote(sold_id)
        quote = spread_quote(bought_quote, sold_quote)
        price = net_price(quote, bought, sold)
        if isinstance(price, str):
            raise _Skip(price)
        self.check_far(PriceSide.BELOW, price, quote)
        most = most_option(price, _ONE, bought.trade_value_multiplier)
        self.check_cash(most)
        legs = [
            {"option_id": bought_id, "effect": "open", "action": "buy", "ratio_quantity": 1},
            {"option_id": sold_id, "effect": "open", "action": "sell", "ratio_quantity": 1},
        ]
        return self._rest(
            step,
            most,
            lambda: self._client.order_option_debit_spread(
                XSP_SYMBOL, 1, price, spread=legs, account_number=self._number
            ),
            self._option_orders,
            on_refusal=on_refusal,
        )

    def _xsp_ready(self) -> str:
        if self._still_open or self._unfinished:
            raise _Skip(XSP_HELD_BACK)
        return self._usable(self._xsp_pick)

    def _xsp_contract(self) -> Contract:
        if self._xsp is None:
            raise _Skip(self._xsp_pick.why)
        contract = contract_of(self._xsp)
        if contract is None:
            raise _Skip(XSP_INCOMPLETE)
        return contract

    @staticmethod
    def _usable(pick: Pick) -> str:
        if pick.value is None:
            raise _Skip(pick.why)
        return pick.value

    def _option_quote(self, option_id: str) -> tuple[OptionInstrument, Quote]:
        instrument = self.skip_unless_read(
            lambda: self._client.get_option_instrument_data_by_id(option_id), "option instrument"
        )
        market = self.skip_unless_read(
            lambda: self._client.get_option_market_data_by_id(option_id), "option quote"
        )
        return instrument, Quote(market.bid_price, market.ask_price)

    def _far_option_order(
        self, step: Step, option_id: str, side: PriceSide
    ) -> tuple[Decimal, Decimal]:
        self._check_session(step)
        instrument, quote = self._option_quote(option_id)
        price = option_price(side, quote, instrument.min_ticks)
        if isinstance(price, str):
            raise _Skip(price)
        self.check_far(side, price, quote)
        most = most_option(price, _ONE, instrument.trade_value_multiplier)
        self.check_cash(most)
        return price, most

    # The read-only option checks: each places nothing, so a failed read doesn't stop the run.

    def _market_data_batches(self, step: Step) -> str:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.market_data_batches(self._client, contract))

    def _finder_by_strike(self, step: Step) -> str:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.finder_by_strike(self._client, contract))

    def _index_chain(self, step: Step) -> str:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.index_chain(self._client, contract))

    def _order_account_filter(self, step: Step) -> str:
        return self._option_read(
            lambda: option_reads.order_account_filter(self._client, self._numbers)
        )

    @staticmethod
    def _option_read(read: Callable[[], str]) -> str:
        try:
            return read()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            return failed(exc)

    def _run_products(self, step: Step) -> None:
        if not self._product_steps:
            self._write([step_line(step.name, skipped(NO_PRODUCT_STEP))])
            return
        for product in self._product_steps:
            row = Step(f"{step.name} ({product.product})", step.section, step.session)
            self._run_step(row, lambda row, product=product: self._product_order(row, product))

    def _product_order(self, step: Step, product: ProductStep) -> str:
        client = self._client
        if self.skip_unless_read(lambda: product.account(client), "product account") is None:
            raise _Skip(NOT_ENABLED)
        contract = self._arguments.product_contracts.get(product.product)
        if contract is None:
            raise _Skip(NO_CONTRACT)
        found = self.skip_unless_read(lambda: product.quote(client, contract), "product quote")
        if found.tick is None or found.tick <= 0:
            raise _Skip(NO_QUOTE)
        quote = Quote(found.bid, found.ask)
        price = step_price(PriceSide.BELOW, quote, found.tick)
        if isinstance(price, str):
            raise _Skip(price)
        self.check_far(PriceSide.BELOW, price, quote)
        quantity = self.skip_unless_read(
            lambda: product.smallest_quantity(client, contract), "smallest quantity"
        )
        order = ProductOrder(contract, quantity, price, self._number)
        most = product.most_cost(order)
        self.check_cash(most)
        screen = self._screen(step, most, cancel_at_once=True)
        order_id = self._send(step, screen, lambda: product.place_buy_limit(client, order))
        if not order_id:
            raise _Stop(step.name, "order answer without an id")

        def reread() -> OrderState:
            return product.order_state(client, order_id)

        return self._cancel(
            step,
            order_id,
            reread,
            lambda: product.cancel(client, order_id),
            lambda: self._await(step, reread, _same, OrderState.CANCELLED, CANCEL_WAIT_SECONDS),
        )

    def _refresh_after_401(self, step: Step) -> str | Outcome:
        try:
            checked = check_refresh(
                step,
                client=self._client,
                gate=self._gate,
                account=self._gate_account_value(),
                check_terminal=lambda: self.check_terminal(step),
            )
        except FullLoginRequiredError as error:
            self._write([step_line(step.name, refused_outcome(error))])
            raise
        if checked.failed:
            self._failures.append(f"{FAILED_STEP}{step.name}")
        return checked.outcome

    def _run_deposit(self, step: Step) -> None:
        deposited = run_deposit(
            step,
            client=self._client,
            gate=self._gate,
            account=self._gate_account_value(),
            check_terminal=lambda: self.check_terminal(step),
        )
        self._record_transfer(step, deposited)

    def _record_transfer(self, step: Step, transferred: Transferred) -> None:
        outcome = _outcome(transferred.outcome)
        self._outcomes.append((step, outcome))
        reason = transferred.reason
        self._write([step_line(step.name, outcome), *([reason] if reason else [])])

    def _run_withdrawal(self, step: Step) -> None:
        withdrawn = run_withdrawal(
            step,
            client=self._client,
            gate=self._gate,
            account=self._gate_account_value(),
            check_terminal=lambda: self.check_terminal(step),
        )
        self._record_transfer(step, withdrawn)
        if withdrawn.stop is not None:
            raise _Stop(step.name, withdrawn.stop)
        if withdrawn.failed:
            self._failures.append(f"{FAILED_STEP}{step.name}")

    def _held_back(self, step: Step) -> bool:
        return _ROUND_TRIPS.index(step) >= self._trips_allowed

    def _penny_round_trip(self, step: Step) -> str | Outcome:
        if self._held_back(step):
            return HELD
        symbol = self._stock
        self._check_session(step)
        quote, tick = self._stock_quote(symbol)
        if quote.ask is None:
            raise _Skip(NO_QUOTE)
        most = most_market_buy(quote.ask, _ONE, tick)
        self.check_cash(most)
        return self.round_trip(
            step,
            most,
            lambda: self._client.order_buy_market(symbol, 1, account_number=self._number),
            lambda quantity: self._client.order_sell_market(
                symbol, quantity, account_number=self._number
            ),
            self._client.get_stock_order_info,
        )

    def _fractional_round_trip(self, step: Step) -> str | Outcome:
        if self._held_back(step):
            return HELD
        symbol = self._fractional
        self._check_session(step)
        quote, _ = self._stock_quote(symbol)
        if quote.ask is None:
            raise _Skip(NO_QUOTE)
        most = most_by_dollar(_ONE, STOCK_QUANTITY_STEP, quote.ask)
        self.check_cash(most)
        return self.round_trip(
            step,
            most,
            lambda: self._client.order_buy_fractional_by_price(
                symbol, 1, account_number=self._number
            ),
            lambda quantity: self._client.order_sell_fractional_by_quantity(
                symbol, quantity, account_number=self._number
            ),
            self._client.get_stock_order_info,
        )

    def round_trip(
        self,
        step: Step,
        most: Decimal,
        buy: Callable[[], _Order | None],
        sell: Callable[[Decimal], _Order | None],
        reread: Callable[[str], _Order],
    ) -> str:
        screen = self._screen(step, most, cancel_at_once=False)
        bought = self._filled(step, self._place(step, screen, buy), reread)
        quantity = _filled_quantity(bought)
        if quantity is None or quantity <= 0:
            raise _Stop(step.name, "filled with no quantity")
        self._mark_unfinished(step)
        try:
            self._check_session(step)
        except _Skip as skip:
            raise _Stop(step.name, skip.reason) from None
        sell_screen = self._screen(step, None, cancel_at_once=False)
        self._filled(step, self._place(step, sell_screen, lambda: sell(quantity)), reread)
        self._mark_finished(step)
        return FILLED

    def _filled(self, step: Step, placed: _Order, reread: Callable[[str], _Order]) -> _Order:
        order_id = self._required(placed.id)
        order = self._await(
            step, lambda: reread(order_id), _state, OrderState.FILLED, FILL_WAIT_SECONDS
        )
        self.mark_closed(step)
        return order

    # The rest of crypto.OrderRun, crypto_trading_api.ApiRun and watchlists.EditRun: the run's
    # own steps use their other methods too.

    @property
    def account_type(self) -> str:
        return self._type

    @property
    def account_number(self) -> str:
        return self._number

    @property
    def other_numbers(self) -> tuple[str, ...]:
        return self._others

    def skip(self, reason: str) -> NoReturn:
        raise _Skip(reason)

    def stop(self, step: Step, cause: str) -> NoReturn:
        raise _Stop(step.name, cause)

    def refused(self, exc: Exception) -> NoReturn:
        raise _Refused(exc)

    def stop_on(self, step: Step, exc: Exception) -> NoReturn:
        # The gate refuses every order request in the no-crypto-account check, so nothing can
        # be left open.
        raise self._record_failure(step, exc, possibly_open=False)

    def rest(
        self,
        step: Step,
        most: Decimal,
        place: Callable[[], _Order | None],
        cancel: Callable[[str], object],
        reread: Callable[[str], _Order],
    ) -> str:
        return self._rest(step, most, place, _OrderKind(cancel, reread))

    @staticmethod
    def _required(value: str | None) -> str:
        if not value:
            msg = "an order id the run checked is missing"
            raise RuntimeError(msg)
        return value
