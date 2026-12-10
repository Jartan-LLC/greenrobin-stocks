"""The final-gate tool's spread steps: each debit spread placed by its rule, held, then cancelled.

Each step sends the legs its rule (``spreads.SPREAD_RULES``) names, at the rule's net price from
quotes read again just before the order, under the rule's cost cap. The spreads run only on a
``margin`` account at ``option_level_3`` with no order of the run still open. The on-tick
control's result decides whether the off-tick spread and the spread at $3.05 run: the section
keeps it, since it runs all four steps and the step table runs the control before them. A placed
spread is read until it rests through its hold, ends or its wait ends, and a resting one is then
cancelled; Robinhood's rejection, failure or cancel is a line, and a fill stops the run.
"""

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final, NoReturn, Protocol, TypeVar

from greenrobin_stocks import Client, OptionInstrument, OptionOrder, OptionTickSchedule
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.confirmation import NO_OPTIONS_LEVEL
from tests.integration.final_gate.orders import Ledger
from tests.integration.final_gate.output import GateAccount, Outcome
from tests.integration.final_gate.picks import NO_USABLE_CONTRACT, NOT_PICKED, OVER_CAP, Pick
from tests.integration.final_gate.safeguards import (
    FILLED_STATES,
    OrderState,
    PriceSide,
    Quote,
    order_state,
    required_id,
)
from tests.integration.final_gate.spread_prices import (
    NO_TICK,
    SpreadTicks,
    most_spread,
    price_kept,
    spread_quote,
)
from tests.integration.final_gate.spreads import (
    SPREAD_RULES,
    Spread,
    SpreadLegs,
    SpreadOrder,
    SpreadRead,
    SpreadRule,
    after_cancel,
    closed_by_robinhood,
    watch_spread,
)
from tests.integration.final_gate.steps import Step

OPTION_LEVEL_3: Final = "option_level_3"
CONTROL_NOT_RESTED: Final = "the on-tick control didn't rest with its price kept"

_ONE: Final = Decimal(1)

_T = TypeVar("_T")


def spreads_allowed(account_type: str, level: str | None) -> bool:
    """Whether the gate account takes the spread steps: ``margin`` at ``option_level_3``."""
    return account_type == "margin" and level == OPTION_LEVEL_3


class SpreadRun(Protocol):
    """The run's safeguards and order machinery, as the spread section uses them.

    Each method that refuses raises the run's own skip or stop, which the run turns into the
    step's line or the end of its order section.
    """

    @property
    def gate_account(self) -> GateAccount:
        """The gate account, whose type decides whether spreads run and which they are sent for."""
        ...

    @property
    def options_level(self) -> str | None:
        """The gate account's options level in effect, or ``None`` when its record gives none."""
        ...

    def skip(self, reason: str) -> NoReturn:
        """Skip the step with ``reason``."""
        ...

    def check_session(self, step: Step) -> None:
        """Skip the step outside its session."""
        ...

    def check_none_open(self) -> None:
        """Skip the step while an order of the run is open or a round trip unfinished."""
        ...

    def option_quote(self, option_id: str) -> tuple[OptionInstrument, Quote]:
        """The option's record and quote, read now; a skip when either read fails."""
        ...

    def check_far(self, side: PriceSide, price: Decimal, quote: Quote) -> None:
        """Skip the step unless ``price`` is far enough from ``quote`` on ``side``."""
        ...

    def check_cash(self, most: Decimal) -> None:
        """Skip the step unless settled cash covers ``most``."""
        ...

    def place_spread(
        self, step: Step, most: Decimal, place: Callable[[], OptionOrder | None]
    ) -> OptionOrder:
        """Place the spread through its approval screen; a refusal ends the step by its reason."""
        ...

    def stopping(self, step: str, read: Callable[[], _T]) -> _T:
        """Return ``read()``, or stop the run at ``step`` on its failure."""
        ...

    def surprise(self, step: Step, state: OrderState) -> NoReturn:
        """Stop the run at ``step`` on an order state it didn't expect, such as a fill."""
        ...

    @property
    def ledger(self) -> Ledger:
        """The lists the run ends with, and each step's outcome."""
        ...

    def cancel_option(self, step: Step, order_id: str) -> OptionOrder:
        """Cancel the option order and give its read-back."""
        ...


class SpreadSection:
    """The spread steps, each run by its rule in ``spreads.SPREAD_RULES``."""

    def __init__(
        self,
        run: SpreadRun,
        *,
        client: Client,
        clock: Clock,
        legs: Mapping[SpreadLegs, tuple[Pick, Pick]],
        multilegs: Mapping[SpreadLegs, OptionTickSchedule | None],
    ) -> None:
        """Build the section on the legs the run picked.

        Args:
            run: The run's safeguards and order machinery.
            client: The run's client, every order through the run's approval gate.
            clock: The run's clock, which the spread's reads wait on.
            legs: The bought and sold legs each step sending them sends; a step whose legs
                weren't picked is skipped as not picked.
            multilegs: The chain's multi-leg tick schedule each step sending those legs is
                priced on.
        """
        self._run = run
        self._client = client
        self._clock = clock
        self._legs = legs
        self._multilegs = multilegs
        self._control: Spread | None = None

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Each spread step's runner."""
        return dict.fromkeys(SPREAD_RULES, self._run_spread)

    def _run_spread(self, step: Step) -> Outcome:
        rule = SPREAD_RULES[step]
        leg_ids = self._leg_ids(rule)
        waits = rule.order is SpreadOrder.AFTER_CONTROL
        if waits and not (self._control is not None and self._control.answered):
            self._run.skip(CONTROL_NOT_RESTED)
        found = self._order(step, rule, leg_ids)
        if rule.order is SpreadOrder.CONTROL:
            self._control = found
        return found.outcome

    def _leg_ids(self, rule: SpreadRule) -> tuple[str, str]:
        """The two legs' option ids; a skip unless the account takes spreads and none is open."""
        account_type, level = self._run.gate_account.type, self._run.options_level
        if not spreads_allowed(account_type, level):
            shown = level or NO_OPTIONS_LEVEL
            self._run.skip(f"gate account not margin at {OPTION_LEVEL_3} ({account_type}, {shown})")
        self._run.check_none_open()
        picked = self._legs.get(rule.legs)
        if picked is None:
            self._run.skip(f"{NO_USABLE_CONTRACT}: {NOT_PICKED}")
        bought, sold = picked
        return self._usable(bought), self._usable(sold)

    def _usable(self, pick: Pick) -> str:
        if pick.value is None:
            self._run.skip(pick.why)
        return pick.value

    def _order(self, step: Step, rule: SpreadRule, leg_ids: tuple[str, str]) -> Spread:
        """Place the spread at its rule's price on quotes read again, skipped above its cap.

        The cap is checked here for every spread, and for the SPX pairs at the pick as well:
        quotes that move between the two change the price sent. A price a schedule gives no tick at is skipped, since the most a
        re-price may cost isn't known there.
        """
        bought_id, sold_id = leg_ids
        self._run.check_session(step)
        bought, bought_quote = self._run.option_quote(bought_id)
        sold, sold_quote = self._run.option_quote(sold_id)
        quote = spread_quote(bought_quote, sold_quote)
        multileg = self._multilegs.get(rule.legs)
        price = rule.price(quote, SpreadTicks.of(bought=bought, sold=sold, multileg=multileg))
        if isinstance(price, str):
            self._run.skip(price)
        self._run.check_far(PriceSide.BELOW, price, quote)
        most = most_spread(price, bought, sold, multileg)
        if most is None:
            self._run.skip(NO_TICK)
        if most > rule.cap:
            self._run.skip(OVER_CAP.format(cap=rule.cap))
        self._run.check_cash(most)
        legs = [
            {"option_id": bought_id, "effect": "open", "action": "buy", "ratio_quantity": 1},
            {"option_id": sold_id, "effect": "open", "action": "sell", "ratio_quantity": 1},
        ]
        number = self._run.gate_account.number
        placed = self._run.place_spread(
            step,
            most,
            lambda: self._client.order_option_debit_spread(
                rule.symbol, 1, price, spread=legs, account_number=number
            ),
        )
        return self._rest(step, placed, price)

    def _rest(self, step: Step, placed: OptionOrder, sent: Decimal) -> Spread:
        """Read a placed spread until it rests, ends or its wait ends, then cancel it.

        Robinhood's rejection, failure or cancel at any read ends the step with a line and no
        stop; a fill stops the run as at every resting order. The last read decides the line.
        """
        order_id = required_id(placed.id)
        watched = watch_spread(
            self._clock,
            placed,
            sent,
            lambda: self._run.stopping(
                step.name, lambda: self._client.get_option_order_info(order_id)
            ),
        )
        if isinstance(watched, SpreadRead):
            state = _state(watched.order)
            if state in FILLED_STATES:
                self._run.surprise(step, state)
            self._run.ledger.still_open.remove(step.name)
            return closed_by_robinhood(step, state, watched.kept)
        after = self._run.cancel_option(step, order_id)
        kept = price_kept(sent, placed.price, after.price)
        return after_cancel(step, watched, _state(after), kept)


def _state(order: OptionOrder) -> OrderState:
    return order_state(order.state, order.processed_quantity)
