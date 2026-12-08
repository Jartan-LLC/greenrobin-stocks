"""The spread steps' reads and answers: what uses nothing of the run but its clock.

The run (``run.py``) places each debit spread, cancels it and decides a stop. This module reads
a placed spread up to its cancel (:func:`watch_spread`), re-reads an option order through its
waiting states (:func:`read_while`, which the XSP orders use too), words how the spread ended
(:class:`Spread`), and says whether that line answers the step's question (:func:`answers`,
and :func:`refusal_answers` for a refusal of the POST).
"""

import enum
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NamedTuple

from greenrobin_stocks import CryptoOrder, OptionOrder, RequestRefusedError, StockOrder
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.output import Outcome, Ran, reason_text
from tests.integration.final_gate.safeguards import (
    RESTING_WORD,
    WAITING_WORDS,
    OrderState,
    PriceKept,
    order_state,
    price_kept,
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
tick value.`` in a live run whose on-tick control, on the same legs, rested with its price
kept. A reason worded otherwise leaves the question open."""
_TICK_STEPS: Final = frozenset({SPX_OFF_TICK_SPREAD, SPX_SCHEDULE_SPREAD})
"""The steps whose question is about the net price's tick, so a refusal naming it answers."""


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
    """Whether Robinhood's 4xx refusal of a spread step's POST answers the step's question.

    A refused POST places nothing, so it has no :class:`Spread`. Only the off-tick spread's
    refusal and the $3.05 spread's can answer, that Robinhood refuses an off-tick net price
    (#151), or holds $3.05 to the legs' ten-cent tick, and only when its reason, read as the
    reason line reads it, contains :data:`TICK_REASON`: a refusal for any other rule, such as
    buying power or market hours, leaves the question open.

    Args:
        step: The spread step, by its row of the step table.
        exc: What the POST raised.

    Returns:
        Whether the refusal answers the step's question.
    """
    if step not in _TICK_STEPS or not isinstance(exc, RequestRefusedError):
        return False
    return TICK_REASON in reason_text(exc.body).casefold()


def answers(step: Step, end: SpreadEnd, kept: PriceKept | None) -> bool:
    """Whether a spread step's end answers the question the step asks.

    The XSP spread asks whether a spread rests, and SPX's on-tick control whether it rests with
    its price kept. SPX's off-tick spread asks whether Robinhood takes an off-tick net price
    (#151): a rest whose price was read answers it, as does a rejection before its cancel,
    since its legs are the control's, which just rested, and its debit passed the cash check. A
    rejection after the cancel was sent carries no reason, so it answers no step. SPX's spread
    at $3.05 asks whether Robinhood holds a net price to the multi-leg tick or the legs': only a
    rest whose price was read answers it, since its legs and its debit aren't the control's, so
    a rejection with no reason could be for them.

    Args:
        step: The spread step, by its row of the step table.
        end: How its order ended.
        kept: Its price word, or ``None`` before any re-read.

    Returns:
        Whether the step's line answers its question.
    """
    priced_rest = end is SpreadEnd.RESTED and kept in {PriceKept.YES, PriceKept.NO}
    if step is SPX_CONTROL_SPREAD:
        return end is SpreadEnd.RESTED and kept is PriceKept.YES
    if step is SPX_OFF_TICK_SPREAD:
        return priced_rest or end is SpreadEnd.REJECTED
    if step is SPX_SCHEDULE_SPREAD:
        return priced_rest
    return step is XSP_DEBIT_SPREAD and end is SpreadEnd.RESTED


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

    order = placed
    for phase in _SPREAD_PHASES:
        order = read_while(clock, order, reread, phase.state_words, phase.seconds)
        if not _open(order):
            return closing(order)
        if state_word(order) != RESTING_WORD:
            last = reread()
            # The state the phase ended in stands, whatever open state the re-read shows.
            sat = StillOpen(f"state {state_word(order)} {phase.when}", rested=False)
            return sat if _open(last) else closing(last)
    last = reread()
    if not _open(last):
        return closing(last)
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
