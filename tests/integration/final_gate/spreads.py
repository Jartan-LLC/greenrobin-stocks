"""The spread steps' rules, reads and answers: what uses nothing of the run but its clock.

:data:`SPREAD_RULES` holds each spread step's rules in one table: what it sends and which of
its ends answer its question. The spread section (``spread_section.py``) places each debit
spread by its rule, and the run cancels it and decides a stop; a spread the library is expected to
refuse is called with no order request let out (:data:`LIBRARY_REFUSED`). This module reads a
placed spread
up to its cancel (:func:`watch_spread`), re-reads an option order through its waiting states
(:func:`read_while`, which the XSP orders use too), words how the spread ended
(:class:`Spread`), and says whether that line answers the step's question (:func:`answers`, and
:func:`refusal_answers` for a refusal of the POST).
"""

import enum
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NamedTuple

from greenrobin_stocks import (
    CryptoOrder,
    OptionOrder,
    RequestRefusedError,
    StockOrder,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.output import Outcome, Ran, reason_text
from tests.integration.final_gate.picks import (
    COST_CAP,
    OFF_TICK_COST_CAP,
    SCHEDULE_COST_CAP,
    SPX_SYMBOL,
    XSP_SYMBOL,
)
from tests.integration.final_gate.safeguards import (
    RESTING_WORD,
    WAITING_WORDS,
    OrderState,
    Quote,
    order_state,
)
from tests.integration.final_gate.spread_prices import (
    PriceKept,
    SpreadTicks,
    off_tick_step_price,
    on_tick_spread_price,
    price_kept,
    schedule_spread_price,
    ticked_spread_price,
)
from tests.integration.final_gate.steps import (
    POLL_SECONDS,
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    SPX_SCHEDULE_SPREAD,
    XSP_DEBIT_SPREAD,
    Step,
)

STATE_WAIT_SECONDS: Final = 60
"""How long an XSP or spread order is re-read while its state is a waiting word."""
HOLD_SECONDS: Final = 30
"""How long a spread is re-read in its resting state before its cancel: only a resting state
that holds through it counts as rested."""
TICK_REASON: Final = "min tick"
"""What a refusal's reason contains, compared without case, when it names the net price's tick.

Robinhood refused the off-tick spread's POST with ``detail: Price does not satisfy the min
tick value.`` in a live run on 2026-12-08 whose on-tick control, on the same legs, rested with
its price kept. A reason worded otherwise leaves the question open."""
MULTILEG_REASON: Final = "not a multiple of the chain's multi-leg tick"
"""What the library's ``ValueError`` says when it refuses a spread's net price at 3.00 and above
off the multi-leg tick of a chain its legs sit on."""
LIBRARY_REFUSED: Final = "raised before sending, ValueError, no order sent"
"""The line of a spread the library refused, as expected, before any order request."""


class SpreadLegs(enum.Enum):
    """Which picked legs a spread step sends."""

    XSP = "XSP"
    """The XSP option and the XSP spread option."""
    SPX = "SPX"
    """SPX's two legs of the on-tick control."""
    SCHEDULE = "SPX at $3.05"
    """SPX's two legs that the spreads off the tick and at $3.05 share."""


class SpreadOrder(enum.Enum):
    """Where a spread step stands to the on-tick control, which the others may wait on."""

    ALONE = "alone"
    """It runs on its own rules."""
    CONTROL = "control"
    """It is the control: the steps after it wait on its answer."""
    AFTER_CONTROL = "after control"
    """It runs only once the control answered."""


NetPrice = Callable[[Quote, SpreadTicks], Decimal | str]
"""A spread step's net price from the spread's quote and its tick schedules, or the reason
none holds."""


_PRICED_REST: Final = frozenset({PriceKept.YES, PriceKept.NO})


@dataclass(frozen=True)
class SpreadRule:
    """One spread step's rules: what it sends, and which of its ends answer its question.

    Attributes:
        symbol: The underlying the spread is sent under.
        legs: Which picked legs it sends.
        price: Its net price, from quotes read again just before the order.
        cap: The most it may cost, checked at the pick for the SPX pairs, and at the send for
            every spread.
        rest_answers: The price words with which a rest answers the step.
        refusal_by_reason: Whether a refusal of its POST (``refusals.is_refusal``) answers it
            when the reason names the tick (:func:`refusal_answers`).
        order: Where it stands to the control: alone, the control, or after it.
        library_refuses: Whether the library is expected to refuse it before any order request,
            with a ``ValueError`` naming the multi-leg tick (:func:`library_refused`): it is
            called with no order request let out, and that refusal is its answer.
    """

    symbol: str
    legs: SpreadLegs
    price: NetPrice
    cap: Decimal
    rest_answers: frozenset[PriceKept]
    refusal_by_reason: bool = False
    order: SpreadOrder = SpreadOrder.ALONE
    library_refuses: bool = False


SPREAD_RULES: Final[Mapping[Step, SpreadRule]] = {
    SPX_CONTROL_SPREAD: SpreadRule(
        SPX_SYMBOL,
        SpreadLegs.SPX,
        on_tick_spread_price,
        COST_CAP,
        rest_answers=frozenset({PriceKept.YES}),
        order=SpreadOrder.CONTROL,
    ),
    SPX_OFF_TICK_SPREAD: SpreadRule(
        SPX_SYMBOL,
        SpreadLegs.SCHEDULE,
        off_tick_step_price,
        OFF_TICK_COST_CAP,
        rest_answers=frozenset(),
        order=SpreadOrder.AFTER_CONTROL,
        library_refuses=True,
    ),
    XSP_DEBIT_SPREAD: SpreadRule(
        XSP_SYMBOL, SpreadLegs.XSP, ticked_spread_price, COST_CAP, rest_answers=frozenset(PriceKept)
    ),
    SPX_SCHEDULE_SPREAD: SpreadRule(
        SPX_SYMBOL,
        SpreadLegs.SCHEDULE,
        schedule_spread_price,
        SCHEDULE_COST_CAP,
        rest_answers=_PRICED_REST,
        refusal_by_reason=True,
        order=SpreadOrder.AFTER_CONTROL,
    ),
}
"""Each spread step's rules, in the order the steps run.

The XSP spread asks whether a spread rests, and SPX's on-tick control whether it rests with its
price kept; the off-tick spread and the spread at $3.05 run only once the control did. The
off-tick spread asks whether the library refuses a net price at 3.00 and above off the chain's
multi-leg tick before sending it, as Robinhood refuses such a price (#151): only the library's
``ValueError`` naming that tick answers it. The spread at $3.05 asks whether Robinhood holds a net
price to the multi-leg tick or the legs'. It sends on the off-tick spread's two legs, which aren't
the control's, with a debit of up to ``SCHEDULE_COST_CAP``, so a rejection with no reason could
be for the legs or the debit: only a rest whose price was read answers it, or a refusal of its
POST whose reason names the tick."""


class SpreadEnd(enum.Enum):
    """How a spread step's order ended, one member per state Robinhood left it in."""

    RESTED = "rested"
    """It rested through its hold, and its cancel was confirmed."""
    NOT_RESTED = "not rested"
    """It sat in another open state, and its cancel was confirmed."""
    REJECTED = "rejected"
    """Robinhood rejected it before its cancel was sent."""
    FAILED = "failed"
    """Robinhood failed it before its cancel was sent."""
    CANCELLED = "cancelled"
    """Robinhood cancelled it before its cancel was sent."""
    REJECTED_AFTER_CANCEL = "rejected after cancel"
    """Robinhood rejected it after its cancel was sent."""
    FAILED_AFTER_CANCEL = "failed after cancel"
    """Robinhood failed it after its cancel was sent."""


_BEFORE_CANCEL: Final[Mapping[OrderState, SpreadEnd]] = {
    OrderState.REJECTED: SpreadEnd.REJECTED,
    OrderState.FAILED: SpreadEnd.FAILED,
    OrderState.CANCELLED: SpreadEnd.CANCELLED,
}
_AFTER_CANCEL: Final[Mapping[OrderState, SpreadEnd]] = {
    OrderState.REJECTED: SpreadEnd.REJECTED_AFTER_CANCEL,
    OrderState.FAILED: SpreadEnd.FAILED_AFTER_CANCEL,
}


def refusal_answers(step: Step, exc: BaseException) -> bool:
    """Whether Robinhood's refusal (``refusals.is_refusal``) of a spread step's POST answers it.

    A refused POST places nothing, so it has no :class:`Spread`. Only a step whose rule has
    ``refusal_by_reason`` can be answered so, and only when the refusal's reason, read as the
    reason line reads it, contains :data:`TICK_REASON`: a refusal for any other rule, such as
    buying power or market hours, leaves the question open.

    Args:
        step: The spread step, by its row of the step table.
        exc: What the POST raised.

    Returns:
        Whether the refusal answers the step's question.
    """
    if not SPREAD_RULES[step].refusal_by_reason or not isinstance(exc, RequestRefusedError):
        return False
    return TICK_REASON in reason_text(exc.body).casefold()


def library_refused(exc: BaseException) -> bool:
    """Whether a spread call raised the library's refusal of a net price off the multi-leg tick.

    Args:
        exc: What the call raised.

    Returns:
        ``True`` for a ``ValueError`` itself, not a subclass, whose message contains
        :data:`MULTILEG_REASON`.
    """
    return type(exc) is ValueError and MULTILEG_REASON in str(exc)


def answers(step: Step, end: SpreadEnd, kept: PriceKept | None) -> bool:
    """Whether a spread step's end answers the question the step asks, by its rule.

    A rest answers when its price word is one of the rule's ``rest_answers``;
    :data:`SPREAD_RULES` says why for each step. Robinhood's rejection, failure or cancel of a
    placed spread carries no reason, so it answers no step.

    Args:
        step: The spread step, by its row of the step table.
        end: How its order ended.
        kept: Its price word, or ``None`` before any re-read.

    Returns:
        Whether the step's line answers its question.
    """
    return end is SpreadEnd.RESTED and kept in SPREAD_RULES[step].rest_answers


@dataclass(frozen=True)
class Spread:
    """How a placed spread ended: its step, its words, its end, and its price word once re-read."""

    step: Step
    words: str
    end: SpreadEnd
    kept: PriceKept | None

    @property
    def answered(self) -> bool:
        """Whether its line answers its step's question, as :func:`answers` says."""
        return answers(self.step, self.end, self.kept)

    @property
    def outcome(self) -> Outcome:
        """Its step's outcome: its words, open unless they answer the step's question."""
        return Outcome(self.words, Ran.YES if self.answered else Ran.UNANSWERED)


@dataclass(frozen=True)
class SpreadRead:
    """An answer about a placed spread: the order, and its price word once it was re-read."""

    order: OptionOrder
    kept: PriceKept | None


@dataclass(frozen=True)
class StillOpen:
    """A spread its reads left open: its words so far, and whether it rested through its hold."""

    words: str
    rested: bool


def closed_by_robinhood(step: Step, state: OrderState, kept: PriceKept | None) -> Spread:
    """How a spread ended that Robinhood rejected, failed or cancelled before its cancel."""
    named = "" if kept is None else f", price kept: {kept.value}"
    happened = "cancelled by Robinhood" if state is OrderState.CANCELLED else state.value
    return Spread(step, f"placed, then {happened}{named}", _BEFORE_CANCEL[state], kept)


def after_cancel(step: Step, watched: StillOpen, state: OrderState, kept: PriceKept) -> Spread:
    """How a spread ended whose cancel was sent, ``state`` being its cancel's read-back."""
    if state is not OrderState.CANCELLED:
        happened = f"placed, then {state.value} after the cancel was sent"
        return Spread(step, f"{happened}, price kept: {kept.value}", _AFTER_CANCEL[state], kept)
    if watched.rested:
        words = f"{watched.words}, cancel confirmed, price kept: {kept.value}"
        return Spread(step, words, SpreadEnd.RESTED, kept)
    return Spread(step, f"{watched.words}, price kept: {kept.value}", SpreadEnd.NOT_RESTED, kept)


class _SpreadPhase(NamedTuple):
    """A phase of a spread's reads before its cancel.

    Attributes:
        state_words: The state words the phase reads on through.
        seconds: How long it reads.
        when: How a line names a state that isn't resting when the phase ends.
    """

    state_words: frozenset[str]
    seconds: int
    when: str


_SPREAD_PHASES: Final = (
    _SpreadPhase(WAITING_WORDS, STATE_WAIT_SECONDS, "when its wait ended"),
    _SpreadPhase(frozenset({RESTING_WORD}), HOLD_SECONDS, "during the hold"),
)


def state_word(order: StockOrder | OptionOrder | CryptoOrder) -> str:
    """An order's state word as a line names it: ``none`` for an order with no state."""
    return order.state or "none"


def _open(order: OptionOrder) -> bool:
    """Whether the order still rests, by its state and its filled quantity."""
    return order_state(order.state, order.processed_quantity) is OrderState.OPEN


def watch_spread(
    clock: Clock, placed: OptionOrder, sent: Decimal, reread: Callable[[], OptionOrder]
) -> SpreadRead | StillOpen:
    """Read a placed spread up to its cancel: the read that closed it, or how it sat.

    The placement answer is the first read. The spread is read while its state is a waiting
    word, then through its hold while it rests, then once more, as the cancel of every resting
    order re-reads it first; the reads stop at the first state that isn't open.

    Args:
        clock: The clock the reads wait on.
        placed: The placement answer.
        sent: The net price sent.
        reread: One read of the order.

    Returns:
        The read that closed it, with its price word, or how it sat when its reads ended.
    """
    if not _open(placed):
        return SpreadRead(placed, None)

    def closing(order: OptionOrder) -> SpreadRead:
        return SpreadRead(order, price_kept(sent, placed.price, order.price))

    def reread_at_end(phase_end: StillOpen | None) -> SpreadRead | StillOpen:
        """The re-read every resting order's cancel takes first: the read that closed it, else
        how the spread sat: ``phase_end`` when a phase ended it, else by the re-read itself."""
        last = reread()
        if not _open(last):
            return closing(last)
        return _held(last) if phase_end is None else phase_end

    order = placed
    for phase in _SPREAD_PHASES:
        order = read_while(clock, order, reread, phase.state_words, phase.seconds)
        if not _open(order):
            return closing(order)
        if state_word(order) != RESTING_WORD:
            # The state the phase ended in stands, whatever open state the re-read shows.
            return reread_at_end(StillOpen(f"state {state_word(order)} {phase.when}", rested=False))
    return reread_at_end(None)


def _held(last: OptionOrder) -> StillOpen:
    """How a spread that stayed open through every phase sat at its cancel's re-read."""
    if state_word(last) != RESTING_WORD:
        return StillOpen(f"state {state_word(last)} at the cancel", rested=False)
    return StillOpen(f"rested (state {RESTING_WORD})", rested=True)


def read_while(
    clock: Clock,
    order: OptionOrder,
    reread: Callable[[], OptionOrder],
    state_words: frozenset[str],
    seconds: int,
) -> OptionOrder:
    """Re-read an open option order while its state word is in ``state_words``, up to ``seconds``.

    Args:
        clock: The clock the reads wait on.
        order: The order in hand.
        reread: One read of the order.
        state_words: The state words to read on through.
        seconds: How long to read.

    Returns:
        The last read: the first that is closed or has another word, or the one in hand when
        the time is up.
    """
    deadline = clock.now() + seconds
    while _open(order) and state_word(order) in state_words and clock.now() < deadline:
        clock.sleep(POLL_SECONDS)
        order = reread()
    return order
