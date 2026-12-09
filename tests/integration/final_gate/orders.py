"""The final gate's order machinery, which the run core and every section share.

``OrderDesk`` sends each order through the approval gate on its own typed approval, refuses
any resend, and keeps the lists the closing lines print: the orders still open, the round
trips unfinished, the transfers whose money may have moved and the steps that failed. It reads
an order back until it rests, fills or ends, cancels it and confirms the cancel, and turns
each refusal or failure into the step's skip, its answer or the run's stop. Every safeguard a
section takes, a session, a far price, settled cash, a terminal, is one of its checks; each
refusal skips the step with its reason, except a non-terminal input, which stops the run.
"""

import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NamedTuple, NoReturn, TypeVar

from greenrobin_stocks import (
    Client,
    CryptoOrder,
    FullLoginRequiredError,
    OptionInstrument,
    OptionOrder,
    StockOrder,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Armed, Declined, Gate, window_approved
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
from tests.integration.final_gate.safeguards import (
    FILLED_STATES,
    OrderState,
    PriceSide,
    Quote,
    Session,
    covers,
    far_enough,
    is_refusal,
    order_state,
    refuses_the_request,
    required_id,
    sent_nothing,
    session_open,
    settled_cash,
)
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


class SectionEnd(Exception):  # noqa: N818 -- the XSP buy limit's rejection, the expected result
    """The XSP buy limit's refusal, which ends the order section; ``ran`` is its count."""

    def __init__(self, ran: Ran) -> None:
        """End the section, the step counted as ``ran``."""
        super().__init__(ran.value)
        self.ran = ran


class RefusedStep(Exception):  # noqa: N818 -- Robinhood's refusal, the answer a step asks for
    """Robinhood's refusal of a step's request, which ends the step; ``ran`` is its count."""

    def __init__(self, exc: BaseException, ran: Ran) -> None:
        """End the step on ``exc``, counted as ``ran``."""
        super().__init__(type(exc).__name__)
        self.exc = exc
        self.ran = ran


class OnRefusal(enum.Enum):
    """What Robinhood's refusal of an order (``safeguards.is_refusal``) means for the run."""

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


def refusal_ending(step: Step, exc: BaseException, on_refusal: OnRefusal) -> RefusalEnding | None:
    """Say how Robinhood's refusal ends ``step``; ``None`` when it isn't a refusal it takes.

    Args:
        step: The step whose request was refused.
        exc: What the request raised.
        on_refusal: What a refusal means for the step.

    Returns:
        ``None`` for a step a refusal stops, or for a failure that isn't a refusal
        (``safeguards.is_refusal``); else whether it ends the section and how it counts.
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


class OrderDesk:
    """Sends, reads back and cancels the run's orders, and keeps the lists the run ends with.

    The run and each section take it: ``crypto.OrderRun``, ``crypto_trading_api.ApiRun``,
    ``watchlists.EditRun``, ``spread_section.SpreadRun`` and ``transfer_section.TransferRun``
    are each the part of it its section uses.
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
        self._stdout = gate.stdout
        self._clock = clock
        self._terminal_checked = False
        self._number = ""
        self._type = ""
        self._level: str | None = None
        self._others: Mapping[str, str] = {}
        self.still_open = StepList()
        """The steps whose orders may still be open."""
        self.unfinished = StepList()
        """The round trips whose bought quantity isn't sold."""
        self.moved = StepList()
        """The transfer steps approved whose step line isn't written: their money may have
        moved."""
        self.failures = StepList()
        """The steps that failed without stopping the run, which fails it at its end."""
        self.outcomes: list[tuple[Step, Outcome]] = []
        """Each step's outcome, in run order."""

    def set_account(
        self, *, number: str, type_: str, level: str | None, others: Mapping[str, str]
    ) -> None:
        """Take the gate account's number, type and options level, and the other numbers' labels."""
        self._number, self._type, self._level, self._others = number, type_, level, others

    def stopping(self, step: str, read: Callable[[], T]) -> T:

        def unread(exc: Exception) -> NoReturn:
            raise Stop(step, error_kind(exc)) from None

        return attempt(read, unread)

    def skip_unless_read(self, fetch: Callable[[], T], what: str) -> T:

        def unread(exc: Exception) -> NoReturn:
            raise Skip(f"{what} not read, {error_kind(exc)}") from None

        return attempt(fetch, unread)

    def check_session(self, step: Step) -> None:
        if step.session is Session.NONE:
            return
        hours = self.skip_unless_read(
            lambda: self._client.get_market_today_hours(MARKET), "market hours"
        )
        if not session_open(hours, step.session, self._clock.now()):
            raise Skip(OUTSIDE_SESSION)

    def check_far(self, side: PriceSide, price: Decimal, quote: Quote) -> None:
        refusal = far_enough(side, price, quote)
        if refusal is not None:
            raise Skip(refusal)

    def check_cash(self, most: Decimal) -> None:
        short = self.cash_short(most)
        if short is not None:
            raise Skip(short)

    def cash_short(self, most: Decimal) -> str | None:
        """Why the gate account's settled cash doesn't cover ``most``; ``None`` when it does."""
        account = attempt(
            lambda: self._client.load_account_profile(account_number=self._number),
            lambda _exc: None,
        )
        settled = None if account is None else settled_cash(account)
        return None if covers(most, settled) else CASH_SHORT

    def check_terminal(self, step: Step) -> None:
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
        window: Armed | None = None
        try:
            # From the typed approval on, the order may go out whatever happens next. One
            # approval lets one request out: a 401's resend would be a second.
            with self._gate.armed(
                screen, resend=False, on_approve=lambda: self.mark_open(step)
            ) as window:
                answer = place()
        except Declined:
            raise StepDeclined from None
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            refusal = refusal_ending(step, exc, on_refusal)
            if refusal is not None:
                self.mark_closed(step)
                if refusal.ends_section:
                    self.write_rejection(step, exc)
                    raise SectionEnd(refusal.ran) from None
                raise RefusedStep(exc, refusal.ran) from None
            raise self.record_failure(
                step,
                exc,
                possibly_open=window_approved(window) and not sent_nothing(exc),
            ) from None
        except BaseException:
            self.note_interrupted(step, window)
            raise
        self.mark_open(step)
        return answer

    def note_interrupted(self, step: Step, window: Armed | None) -> None:
        """Write the step's line when an interruption came before its approval: nothing was sent."""
        if not window_approved(window):
            self.write([step_line(step.name, NOT_SENT)])

    def write_rejection(self, step: Step, exc: BaseException) -> None:
        self.write(rejection_lines(step.name, exc, self.gate_account))

    def record_failure(self, step: Step, exc: BaseException, *, possibly_open: bool) -> Stop:
        self.write_rejection(step, exc)
        if possibly_open:
            self.mark_open(step)
        else:
            self.mark_closed(step)
        return Stop(step.name, error_kind(exc))

    def mark_open(self, step: Step) -> None:
        self.still_open.add(step.name)

    def mark_closed(self, step: Step) -> None:
        self.still_open.remove(step.name)

    def mark_unfinished(self, step: Step) -> None:
        self.unfinished.add(step.name)

    def mark_finished(self, step: Step) -> None:
        self.unfinished.remove(step.name)

    def record_surprise(self, step: Step, state: OrderState, *, waited: bool = False) -> Stop:
        if state in FILLED_STATES:
            self.mark_unfinished(step)
        if state in ENDED | {OrderState.FILLED, OrderState.CANCELLED}:
            self.mark_closed(step)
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
        self.mark_closed(step)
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
        screen = self.screen(step, most, Ending.NO_CANCEL)
        bought = self.filled(step, self.place(step, screen, buy), reread)
        # Filled means shares were bought, even when the read gives no quantity to sell back.
        self.mark_unfinished(step)
        quantity = filled_quantity(bought)
        if quantity is None or quantity <= 0:
            raise Stop(step.name, "filled with no quantity")
        try:
            self.check_session(step)
        except Skip as skip:
            raise Stop(step.name, skip.reason) from None
        sell_screen = self.screen(step, None, Ending.NO_CANCEL)
        self.filled(step, self.place(step, sell_screen, lambda: sell(quantity)), reread)
        self.mark_finished(step)
        return Outcome(FILLED)

    def filled(self, step: Step, placed: Order, reread: Callable[[str], Order]) -> Order:
        order_id = required_id(placed.id)
        order = self.await_state(
            step, lambda: reread(order_id), state_of_order, OrderState.FILLED, FILL_WAIT_SECONDS
        )
        self.mark_closed(step)
        return order

    def place_spread(
        self, step: Step, most: Decimal, place: Callable[[], OptionOrder | None]
    ) -> OptionOrder:
        screen = self.screen(step, most, HeldFor(HOLD_SECONDS))
        return self.place(step, screen, place, on_refusal=OnRefusal.BY_REASON)

    def stop_unless_read(self, step: Step, read: Callable[[], T]) -> T:
        return self.stopping(step.name, read)

    def surprise(self, step: Step, state: OrderState) -> NoReturn:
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
        self.mark_closed(step)
        return order

    @property
    def options_level(self) -> str | None:
        return self._level

    @property
    def gate_account(self) -> GateAccount:
        return GateAccount(self._number, self._type, self._others)

    def skip(self, reason: str) -> NoReturn:
        raise Skip(reason)

    def stop(self, step: Step, cause: str) -> NoReturn:
        raise Stop(step.name, cause)

    def end_step(self, step: Step, outcome: Outcome, lines: Sequence[str]) -> None:
        self.outcomes.append((step, outcome))
        self.write(lines)

    def fail(self, step: Step) -> None:
        self.failures.add(step.name)

    def refused(self, exc: Exception, *, answered: bool) -> NoReturn:
        raise RefusedStep(exc, Ran.YES if answered else Ran.UNANSWERED)

    def stop_on(self, step: Step, exc: Exception) -> NoReturn:
        # The gate refuses every order request in the no-crypto-account check, so nothing can
        # be left open.
        raise self.record_failure(step, exc, possibly_open=False)

    def rest(
        self,
        step: Step,
        most: Decimal,
        place: Callable[[], Order | None],
        cancel: Callable[[str], object],
        reread: Callable[[str], Order],
    ) -> Outcome:
        return self.rest_order(step, most, place, OrderKind(cancel, reread))

    def check_none_open(self) -> None:
        if self.still_open or self.unfinished:
            raise Skip(XSP_HELD_BACK)

    def option_quote(self, option_id: str) -> tuple[OptionInstrument, Quote]:
        instrument = self.skip_unless_read(
            lambda: self._client.get_option_instrument_data_by_id(option_id), "option instrument"
        )
        market = self.skip_unless_read(
            lambda: self._client.get_option_market_data_by_id(option_id), "option quote"
        )
        return instrument, Quote(market.bid_price, market.ask_price)

    def write(self, lines: Sequence[str]) -> None:
        self._stdout.write("".join(f"{line}\n" for line in lines))
        self._stdout.flush()
