"""The final gate's order machinery, which the run core and every section share.

``OrderDesk`` sends each order through the approval gate on its own typed approval, refuses any
resend, and keeps in its ``Ledger`` the lists the closing lines print: the orders still open, the
round trips unfinished, the transfers whose money may have moved and the steps that failed. It reads
an order back until it rests, fills or ends, cancels it and confirms the cancel, and turns each
refusal or failure into the step's skip, its answer or the run's stop. Every safeguard a section
takes, a session, a far price, settled cash, a terminal, is one of its checks; each refusal skips
the step with its reason, except a non-terminal input, which stops the run.

Robinhood may keep a cancelled order's cash held for a while after the cancel. So the desk
records the gate account's held cash from before each buy it sends and the run cancels, and the
next buy's cash check first waits, for at most ``RELEASE_SECONDS``, for the held cash to fall back
to that record. Only held cash is watched: settled cash a fill or a transfer spent plays no part.
"""

import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, NamedTuple, NoReturn, TypeVar

from greenrobin_stocks import (
    Account,
    Client,
    CryptoOrder,
    OptionInstrument,
    OptionOrder,
    StockOrder,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Armed, Gate, window_approved
from tests.integration.final_gate.output import (
    FILLED,
    NOT_SENT,
    RESTED,
    Ending,
    GateAccount,
    HeldFor,
    OrderEnding,
    Outcome,
    Ran,
    Screen,
    cancel_reply_line,
    error_kind,
    rejection_lines,
    step_line,
)
from tests.integration.final_gate.refusals import (
    is_refusal,
    refuses_the_request,
)
from tests.integration.final_gate.safeguards import (
    FILLED_STATES,
    OrderState,
    PriceSide,
    Quote,
    Session,
    covers,
    far_enough,
    order_state,
    required_id,
    session_open,
    settled_cash,
)
from tests.integration.final_gate.sending import NotSent, send_once
from tests.integration.final_gate.spreads import (
    HOLD_SECONDS,
    refusal_answers,
)
from tests.integration.final_gate.steps import (
    POLL_SECONDS,
    Step,
)

CANCEL_WAIT_SECONDS: Final = 60
FILL_WAIT_SECONDS: Final = 120
MARKET: Final = "XNYS"
"""The market whose hours decide whether a step's session is open."""
OUTSIDE_SESSION: Final = "outside its session"
CASH_SHORT: Final = "settled cash short"
RELEASE_SECONDS: Final = 60
"""How long a buy's cash check waits for held cash an earlier order of the run left."""
WAIT_LINE: Final = (
    f"waiting up to {RELEASE_SECONDS} seconds for the gate account's held cash to fall back"
)
NOT_BACK_LINE: Final = (
    f"held cash not back to its level from before the earlier order after {RELEASE_SECONDS} "
    "seconds; the step's checks go on"
)
XSP_HELD_BACK: Final = "round trip unfinished or order open"
ENDED: Final = frozenset({OrderState.REJECTED, OrderState.FAILED})
"""The states Robinhood ends an order in itself; at a spread, a line, not a stop."""

T = TypeVar("T")
Order = StockOrder | OptionOrder | CryptoOrder
PlacedT = TypeVar("PlacedT", bound=Order)


class Skip(Exception):  # noqa: N818 -- a refusal by the tool, caught in the run
    """A step's skip, with the reason its line gives."""

    def __init__(self, reason: str) -> None:
        """Skip for ``reason``."""
        super().__init__(reason)
        self.reason = reason


class StepDeclined(Exception):  # noqa: N818 -- the owner's decline, caught in the run
    """The owner declined the step's approval screen."""


class Stop(Exception):  # noqa: N818 -- the end of the order section, caught in the run
    """The run's stop at ``step``, for ``cause``."""

    def __init__(self, step: str, cause: str) -> None:
        """Stop at ``step`` for ``cause``."""
        super().__init__(cause)
        self.step = step
        self.cause = cause


class RefusedStep(Exception):  # noqa: N818 -- Robinhood's refusal, the answer a step asks for
    """Robinhood's refusal of a step's request, which ends the step; ``ran`` is its count.

    ``ends_section`` ends the order section too, as the XSP buy limit's refusal does.
    """

    def __init__(self, exc: BaseException, ran: Ran, *, ends_section: bool = False) -> None:
        """End the step on ``exc``, counted as ``ran``, and the section when ``ends_section``."""
        super().__init__(type(exc).__name__)
        self.exc = exc
        self.ran = ran
        self.ends_section = ends_section


class OnRefusal(enum.Enum):
    """What Robinhood's refusal of an order (``refusals.is_refusal``) means for the run."""

    STOPS = "stops"
    """A surprise: the order section ends at once."""
    ENDS_SECTION = "ends section"
    """The XSP buy limit's expected result: the run's last order, and it exits 0."""
    IS_ANSWER = "is answer"
    """The step asked whether Robinhood takes a form: the run goes on."""
    BY_REASON = "by reason"
    """A spread step's refusal, whose reason may name any rule: it answers the step's question
    only when ``spreads.refusal_answers`` says so; either way the run goes on."""


class RefusalEnding(NamedTuple):
    """How a refusal a step takes ends it.

    Attributes:
        ends_section: Whether it ends the order section, as the XSP buy limit's does.
        ran: Whether the step counts as run: only on a refusal of the request itself that the
            step takes as its answer.
    """

    ends_section: bool
    ran: Ran


def cash_short_of(most: Decimal, account: Account | None) -> str | None:
    """Why the gate account's settled cash doesn't cover ``most``; ``None`` when it does.

    Args:
        most: The most the buy can cost.
        account: The gate account, read just before the buy, or ``None`` when the read failed.

    Returns:
        :data:`CASH_SHORT` unless the read gave settled cash of at least ``most``.
    """
    settled = None if account is None else settled_cash(account)
    return None if covers(most, settled) else CASH_SHORT


def held_back(account: Account, before: Decimal) -> bool:
    """Whether the account's held cash is still above ``before``; a missing figure counts as back.

    Args:
        account: The gate account, as just read.
        before: Its held cash from before the earlier order.

    Returns:
        ``True`` when ``cash_held_for_orders`` is present and more than ``before``.
    """
    held = account.cash_held_for_orders
    return held is not None and held > before


def refusal_ending(step: Step, exc: BaseException, on_refusal: OnRefusal) -> RefusalEnding | None:
    """Say how Robinhood's refusal ends ``step``; ``None`` when it isn't a refusal it takes.

    Args:
        step: The step whose request was refused.
        exc: What the request raised.
        on_refusal: What a refusal means for the step.

    Returns:
        ``None`` for a step a refusal stops, or for a failure that isn't a refusal
        (``refusals.is_refusal``); else whether it ends the section and how it counts.
    """
    if on_refusal is OnRefusal.STOPS or not is_refusal(exc):
        return None
    # The section-ending and the form-asking steps take any refusal as their answer.
    takes = refusal_answers(step, exc) if on_refusal is OnRefusal.BY_REASON else True
    ran = Ran.YES if takes and refuses_the_request(exc) else Ran.UNANSWERED
    return RefusalEnding(on_refusal is OnRefusal.ENDS_SECTION, ran)


@dataclass(frozen=True)
class OrderKind:
    """How an order of one kind is cancelled and read again, by its id."""

    cancel: Callable[[str], object]
    reread: Callable[[str], Order]


def filled_quantity(order: Order) -> Decimal | None:
    """The quantity an order filled, as its kind's record names it."""
    if isinstance(order, OptionOrder):
        return order.processed_quantity
    return order.cumulative_quantity


def state_of_order(order: Order) -> OrderState:
    """The state an order's record shows."""
    return order_state(order.state, filled_quantity(order))


def same_state(state: OrderState) -> OrderState:
    """``state`` itself, for a read that already gives an ``OrderState``."""
    return state


class StepList:
    """Step names in the order they were added, each at most once."""

    def __init__(self) -> None:
        """Start empty."""
        self._names: list[str] = []

    def add(self, name: str) -> None:
        """Add ``name`` unless it is listed."""
        if name not in self._names:
            self._names.append(name)

    def remove(self, name: str) -> None:
        """Take ``name`` off, when it is listed."""
        if name in self._names:
            self._names.remove(name)

    def __contains__(self, name: object) -> bool:
        """Whether ``name`` is listed."""
        return name in self._names

    def __bool__(self) -> bool:
        """Whether any step is listed."""
        return bool(self._names)

    @property
    def names(self) -> list[str]:
        """The listed names, in order."""
        return list(self._names)


@dataclass
class Ledger:
    """The lists the run ends with, by step name, and each step's outcome.

    Attributes:
        still_open: The steps whose orders may still be open.
        unfinished: The round trips whose bought quantity isn't sold.
        moved: The transfer steps approved whose step line isn't written: their money may
            have moved.
        failures: The steps that failed without stopping the run, which fails it at its end.
        outcomes: Each step's outcome, in run order.
    """

    still_open: StepList = field(default_factory=StepList)
    unfinished: StepList = field(default_factory=StepList)
    moved: StepList = field(default_factory=StepList)
    failures: StepList = field(default_factory=StepList)
    outcomes: list[tuple[Step, Outcome]] = field(default_factory=list[tuple[Step, Outcome]])


class OrderDesk:
    """Sends, reads back and cancels the run's orders; its ledger keeps the lists the run ends with.

    The run and each section take it, the one way a section reaches the run. Each method that
    refuses raises the run's own skip, decline or stop, which the run turns into the step's line
    or the end of its order section.
    """

    def __init__(self, *, client: Client, gate: Gate, clock: Clock) -> None:
        """Send through ``gate`` on ``client``, waiting on ``clock``; the account comes later.

        Args:
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate, which also carries the owner's input and the output.
            clock: The run's clock.
        """
        self._client = client
        self._gate = gate
        self._stdin = gate.stdin
        self._clock = clock
        self._terminal_checked = False
        self._number = ""
        self._type = ""
        self._level: str | None = None
        self._others: Mapping[str, str] = {}
        self._held_candidate: Decimal | None = None
        self._held_before: Decimal | None = None
        self.ledger = Ledger()
        """The lists the run ends with, and each step's outcome."""

    def set_account(
        self, *, number: str, type_: str, level: str | None, others: Mapping[str, str]
    ) -> None:
        """Take the gate account's number, type and options level, and the other numbers' labels."""
        self._number, self._type, self._level, self._others = number, type_, level, others

    def mask_also(self, number: str, label: str) -> None:
        """Show ``number`` as ``{label}`` on every later screen and reason line, as ``others`` are."""
        self._others = {**self._others, number: label}

    def stopping(self, step: str, read: Callable[[], T]) -> T:
        """Return ``read()``, or stop the run at ``step`` on its failure."""

        def unread(exc: Exception) -> NoReturn:
            raise Stop(step, error_kind(exc)) from None

        return attempt(read, unread)

    def skip_unless_read(self, fetch: Callable[[], T], what: str) -> T:
        """Return ``fetch()``, or skip the step as ``<what> not read, <error kind>``."""

        def unread(exc: Exception) -> NoReturn:
            raise Skip(f"{what} not read, {error_kind(exc)}") from None

        return attempt(fetch, unread)

    def check_session(self, step: Step) -> None:
        """Skip the step outside its session."""
        if step.session is Session.NONE:
            return
        hours = self.skip_unless_read(
            lambda: self._client.get_market_today_hours(MARKET), "market hours"
        )
        if not session_open(hours, step.session, self._clock.now()):
            raise Skip(OUTSIDE_SESSION)

    def check_far(self, side: PriceSide, price: Decimal, quote: Quote) -> None:
        """Skip the step unless ``price`` is far enough from ``quote`` on ``side``."""
        refusal = far_enough(side, price, quote)
        if refusal is not None:
            raise Skip(refusal)

    def check_cash(self, most: Decimal) -> None:
        """Skip the step unless the gate account's settled cash covers ``most``.

        While the desk holds a record of held cash from before an earlier order, the check first
        waits for the held cash to fall back to it (:meth:`_await_release`), then checks the last
        read. The record is cleared once the account is read, and the held cash of the read the
        check takes is kept for :meth:`send` to record. A failed first read keeps the record for
        the next buy and skips the step as short.
        """
        account = attempt(self._gate_account, lambda _exc: None)
        if account is not None:
            before, self._held_before = self._held_before, None
            if before is not None and held_back(account, before):
                account = self._await_release(account, before)
            self._held_candidate = account.cash_held_for_orders
        short = cash_short_of(most, account)
        if short is not None:
            raise Skip(short)

    def _await_release(self, account: Account, before: Decimal) -> Account:
        """Re-read the gate account until its held cash is back to ``before``, or the time is up.

        Args:
            account: The read whose held cash is above ``before``.
            before: The held cash from before the earlier order.

        Returns:
            The last read: the first whose held cash is back, or the one at the end of
            :data:`RELEASE_SECONDS`.

        Raises:
            Skip: A re-read failed, as ``gate account not read, <error kind>``.
        """
        self.write([WAIT_LINE])
        deadline = self._clock.now() + RELEASE_SECONDS
        while self._clock.now() < deadline:
            self._clock.sleep(POLL_SECONDS)
            account = self.skip_unless_read(self._gate_account, "gate account")
            if not held_back(account, before):
                return account
        self.write([NOT_BACK_LINE])
        return account

    def cash_short(self, most: Decimal) -> str | None:
        """Why the gate account's settled cash doesn't cover ``most``; ``None`` when it does."""
        return cash_short_of(most, attempt(self._gate_account, lambda _exc: None))

    def _gate_account(self) -> Account:
        """The gate account, read from the account listing now."""
        return self._client.load_account_profile(account_number=self._number)

    def check_terminal(self, step: Step) -> None:
        """Stop the run at its first prompt when the owner's input isn't a terminal."""
        if self._terminal_checked:
            return
        self._terminal_checked = True
        if not self._stdin.isatty():
            raise Stop(step.name, "input is not a terminal")

    def screen(
        self,
        step: Step,
        most: Decimal | None,
        ending: OrderEnding,
    ) -> Screen:
        return Screen(step.name, self.gate_account, most, ending)

    def place(
        self,
        step: Step,
        screen: Screen,
        place: Callable[[], PlacedT | None],
        *,
        on_refusal: OnRefusal = OnRefusal.STOPS,
    ) -> PlacedT:
        order = self.send(step, screen, place, on_refusal=on_refusal)
        if order is None:
            raise Stop(step.name, "order answer without a body")
        if order.id is None:
            raise Stop(step.name, "order answer without an id")
        return order

    def send(
        self,
        step: Step,
        screen: Screen,
        place: Callable[[], T],
        *,
        on_refusal: OnRefusal = OnRefusal.STOPS,
    ) -> T:
        self.check_terminal(step)
        sent = send_once(
            self._gate,
            screen,
            place,
            on_approve=lambda: self.ledger.still_open.add(step.name),
            on_interrupt=lambda window: self.note_interrupted(step, window),
        )
        candidate, self._held_candidate = self._held_candidate, None
        if not isinstance(sent, NotSent):
            self.ledger.still_open.add(step.name)
            # Only a buy the run cancels can leave cash held into the next buy's check.
            if screen.most_cost is not None and screen.ending is not Ending.NO_CANCEL:
                self._held_before = candidate
            return sent
        if sent.error is None:
            raise StepDeclined
        exc = sent.error
        refusal = refusal_ending(step, exc, on_refusal)
        if refusal is not None:
            self.ledger.still_open.remove(step.name)
            raise RefusedStep(exc, refusal.ran, ends_section=refusal.ends_section)
        raise self.record_failure(step, exc, possibly_open=sent.may_have_been_taken)

    def note_interrupted(self, step: Step, window: Armed | None) -> None:
        """Write the step's line when an interruption came before its approval: nothing was sent."""
        if not window_approved(window):
            self.write([step_line(step.name, NOT_SENT)])

    def write_rejection(self, step: Step, exc: BaseException) -> None:
        """Write the step's line for a failed request, and Robinhood's reason when it gave one."""
        self.write(rejection_lines(step.name, exc, self.gate_account))

    def record_failure(self, step: Step, exc: BaseException, *, possibly_open: bool) -> Stop:
        self.write_rejection(step, exc)
        if possibly_open:
            self.ledger.still_open.add(step.name)
        else:
            self.ledger.still_open.remove(step.name)
        return Stop(step.name, error_kind(exc))

    def record_surprise(self, step: Step, state: OrderState, *, waited: bool = False) -> Stop:
        if state in FILLED_STATES:
            self.ledger.unfinished.add(step.name)
        if state in ENDED | {OrderState.FILLED, OrderState.CANCELLED}:
            self.ledger.still_open.remove(step.name)
        cause = f"{state.value} when its wait ended" if waited else state.value
        return Stop(step.name, cause)

    def rest_order(
        self,
        step: Step,
        most: Decimal | None,
        place: Callable[[], Order | None],
        kind: OrderKind,
        *,
        on_refusal: OnRefusal = OnRefusal.STOPS,
    ) -> Outcome:
        screen = self.screen(step, most, Ending.AT_ONCE)
        order = self.place(step, screen, place, on_refusal=on_refusal)
        state = state_of_order(order)
        if state is not OrderState.OPEN:
            raise self.record_surprise(step, state)
        self.cancel_order(step, required_id(order.id), kind)
        return Outcome(RESTED)

    def cancel_order(self, step: Step, order_id: str, kind: OrderKind) -> Order:
        """Cancel an open order and confirm it; give the read taken before the cancel."""
        return self.cancel_read(
            step,
            order_id,
            lambda: kind.reread(order_id),
            state_of_order,
            cancel=lambda: kind.cancel(order_id),
            confirm=lambda: self.wait_for(
                step, order_id, kind, OrderState.CANCELLED, CANCEL_WAIT_SECONDS
            ),
        )

    def cancel_read(  # noqa: PLR0913 -- the order, its read and state, its cancel and the read-back
        self,
        step: Step,
        order_id: str,
        read: Callable[[], T],
        state_of: Callable[[T], OrderState],
        *,
        cancel: Callable[[], object],
        confirm: Callable[[], object],
    ) -> T:
        """Cancel an open order, then confirm it; give the read taken before the cancel."""
        # Re-read first: an order that filled meanwhile is a position to unwind, not an
        # order to cancel, and its cancel would fail as if the order were still open.
        found = self.stopping(step.name, read)
        current = state_of(found)
        if current is not OrderState.OPEN:
            raise self.record_surprise(step, current)
        self.send_cancel(step, order_id, cancel)
        confirm()
        self.ledger.still_open.remove(step.name)
        return found

    def send_cancel(self, step: Step, order_id: str, cancel: Callable[[], object]) -> None:
        """Send a cancel through the gate and print its reply; a failure stops the run."""

        def cancelled() -> object:
            with self._gate.cancelling(order_id):
                return cancel()

        def failed_cancel(exc: Exception) -> NoReturn:
            raise self.record_failure(step, exc, possibly_open=True) from None

        reply = attempt(cancelled, failed_cancel)
        self.write([cancel_reply_line(step.name, reply)])

    def wait_for(
        self, step: Step, order_id: str, kind: OrderKind, wanted: OrderState, seconds: int
    ) -> Order:
        return self.await_state(
            step, lambda: kind.reread(order_id), state_of_order, wanted, seconds
        )

    def await_state(  # noqa: PLR0913 -- the read, its state, the states that end it and the wait
        self,
        step: Step,
        read: Callable[[], T],
        state_of: Callable[[T], OrderState],
        wanted: OrderState,
        seconds: int,
        *,
        ends: frozenset[OrderState] = frozenset(),
    ) -> T:
        """Read until the state is ``wanted`` or one of ``ends``, and give that answer.

        A waiting state is read again until ``seconds`` pass; any other state stops the run.
        """
        deadline = self._clock.now() + seconds
        while True:
            answer = self.stopping(step.name, read)
            state = state_of(answer)
            if state is wanted or state in ends:
                return answer
            waiting = state is OrderState.OPEN or (
                wanted is OrderState.FILLED and state is OrderState.PARTLY_FILLED
            )
            if not waiting:
                raise self.record_surprise(step, state)
            if self._clock.now() >= deadline:
                raise self.record_surprise(step, state, waited=True)
            self._clock.sleep(POLL_SECONDS)

    def round_trip(
        self,
        step: Step,
        most: Decimal,
        buy: Callable[[], Order | None],
        sell: Callable[[Decimal], Order | None],
        reread: Callable[[str], Order],
    ) -> Outcome:
        """Buy on approval, wait for the fill, then sell exactly the filled quantity."""
        screen = self.screen(step, most, Ending.NO_CANCEL)
        bought = self.filled(step, self.place(step, screen, buy), reread)
        # Filled means shares were bought, even when the read gives no quantity to sell back.
        self.ledger.unfinished.add(step.name)
        quantity = filled_quantity(bought)
        if quantity is None or quantity <= 0:
            raise Stop(step.name, "filled with no quantity")
        try:
            self.check_session(step)
        except Skip as skip:
            raise Stop(step.name, skip.reason) from None
        sell_screen = self.screen(step, None, Ending.NO_CANCEL)
        self.filled(step, self.place(step, sell_screen, lambda: sell(quantity)), reread)
        self.ledger.unfinished.remove(step.name)
        return Outcome(FILLED)

    def filled(self, step: Step, placed: Order, reread: Callable[[str], Order]) -> Order:
        order_id = required_id(placed.id)
        order = self.await_state(
            step, lambda: reread(order_id), state_of_order, OrderState.FILLED, FILL_WAIT_SECONDS
        )
        self.ledger.still_open.remove(step.name)
        return order

    def place_spread(
        self, step: Step, most: Decimal, place: Callable[[], OptionOrder | None]
    ) -> OptionOrder:
        """Place the spread through its approval screen; a refusal ends the step by its reason."""
        screen = self.screen(step, most, HeldFor(HOLD_SECONDS))
        return self.place(step, screen, place, on_refusal=OnRefusal.BY_REASON)

    def surprise(self, step: Step, state: OrderState) -> NoReturn:
        """Stop the run at ``step`` on an order state it didn't expect, such as a fill."""
        raise self.record_surprise(step, state)

    def cancel_option(self, step: Step, order_id: str) -> OptionOrder:
        """Cancel the option order and give its read-back: cancelled, or a state Robinhood ended
        it in."""
        self.send_cancel(step, order_id, lambda: self._client.cancel_option_order(order_id))
        order = self.await_state(
            step,
            lambda: self._client.get_option_order_info(order_id),
            state_of_order,
            OrderState.CANCELLED,
            CANCEL_WAIT_SECONDS,
            ends=ENDED,
        )
        self.ledger.still_open.remove(step.name)
        return order

    @property
    def options_level(self) -> str | None:
        """The gate account's options level in effect, or ``None`` when its record gives none."""
        return self._level

    @property
    def gate_account(self) -> GateAccount:
        """The gate account, which every approval screen shows with its numbers masked."""
        return GateAccount(self._number, self._type, self._others)

    def skip(self, reason: str) -> NoReturn:
        """Skip the step with ``reason``."""
        raise Skip(reason)

    def stop(self, step: Step, cause: str) -> NoReturn:
        """Stop the run at ``step`` for ``cause``."""
        raise Stop(step.name, cause)

    def end_step(self, step: Step, outcome: Outcome, lines: Sequence[str]) -> None:
        """Record ``step``'s outcome and write its lines."""
        self.ledger.outcomes.append((step, outcome))
        self.write(lines)

    def fail(self, step: Step) -> None:
        """Fail the run at its end for ``step``."""
        self.ledger.failures.add(step.name)

    def refused(self, exc: Exception, *, answered: bool) -> NoReturn:
        """End the step on Robinhood's refusal, printed with its reason line.

        ``answered`` says whether the refusal answers the step's question.
        """
        raise RefusedStep(exc, Ran.YES if answered else Ran.UNANSWERED)

    def stop_with_nothing_open(self, step: Step, exc: Exception) -> NoReturn:
        """Stop the run at ``step`` on what an order call raised, with nothing left open."""
        # Each caller makes its order call with the gate refusing every order request, the
        # no-crypto-account check and the off-tick spread alike, so nothing can be left open.
        raise self.record_failure(step, exc, possibly_open=False)

    def rest(
        self,
        step: Step,
        most: Decimal,
        place: Callable[[], Order | None],
        cancel: Callable[[str], object],
        reread: Callable[[str], Order],
    ) -> Outcome:
        """Place a resting order on approval, cancel it at once and confirm the cancel."""
        return self.rest_order(step, most, place, OrderKind(cancel, reread))

    def check_none_open(self) -> None:
        """Skip the step while an order of the run is open or a round trip unfinished."""
        if self.ledger.still_open or self.ledger.unfinished:
            raise Skip(XSP_HELD_BACK)

    def option_quote(self, option_id: str) -> tuple[OptionInstrument, Quote]:
        """The option's record and quote, read now; a skip when either read fails."""
        instrument = self.skip_unless_read(
            lambda: self._client.get_option_instrument_data_by_id(option_id), "option instrument"
        )
        market = self.skip_unless_read(
            lambda: self._client.get_option_market_data_by_id(option_id), "option quote"
        )
        return instrument, Quote(market.bid_price, market.ask_price)

    def write(self, lines: Sequence[str]) -> None:
        """Write ``lines`` to the owner's screen through the gate."""
        self._gate.show(lines)
