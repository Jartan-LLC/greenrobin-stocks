"""The final-gate tool's spread steps: each debit spread placed by its rule, held, then cancelled.

Each step sends the legs its rule (``spreads.SPREAD_RULES``) names, at the rule's net price from
quotes read again just before the order, under the rule's cost cap. The spreads run only on a
``margin`` account at ``option_level_3`` with no order of the run still open. The on-tick
control's result decides whether the off-tick spread and the spread at $3.05 run: the section
keeps it, since it runs all four steps and the step table runs the control before them. A placed
spread is read until it rests through its hold, ends or its wait ends, and a resting one is then
cancelled; Robinhood's rejection, failure or cancel is a line, and a fill stops the run. A spread
the library is expected to refuse (``SpreadRule.library_refuses``) is shown on its own approval
screen, then called inside the gate's refusing window, so no order request can leave: the
library's refusal is its line, and any other end stops the run with nothing open.

Each spread's price and cost come from one pricing half, :meth:`SpreadSection._figures`, which
its runner calls between its session check and its cash check, and its planner calls for the
confirmation screen (:meth:`SpreadSection.planners`).
"""

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final

from greenrobin_stocks import Client, FullLoginRequiredError, OptionOrder, OptionTickSchedule
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.confirmation import NO_OPTIONS_LEVEL, Plan, plan_of
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.orders import OrderDesk
from tests.integration.final_gate.output import (
    DECLINED,
    Ending,
    Outcome,
    Screen,
    note_screen,
)
from tests.integration.final_gate.picks import NO_USABLE_CONTRACT, NOT_PICKED, OVER_CAP, Pick
from tests.integration.final_gate.safeguards import (
    FILLED_STATES,
    OrderState,
    PriceSide,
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
    LIBRARY_REFUSED,
    SPREAD_RULES,
    Spread,
    SpreadLegs,
    SpreadOrder,
    SpreadRead,
    SpreadRule,
    after_cancel,
    closed_by_robinhood,
    library_refused,
    watch_spread,
)
from tests.integration.final_gate.steps import Step

OPTION_LEVEL_3: Final = "option_level_3"
CONTROL_NOT_RESTED: Final = "the on-tick control didn't rest with its price kept"
SPREAD_METHOD: Final = "order_option_debit_spread"
"""The method a spread step calls, which a refused spread's screen names."""
REFUSAL_NOTE: Final = (
    "the library is expected to raise ValueError before sending: it sends no order request"
)
REFUSED_SPREAD_ANSWERED: Final = "order answer for a spread the library should refuse"
"""The stop's cause when a refused spread's call returns: the library claims it sent an order."""

_ONE: Final = Decimal(1)


def spreads_allowed(account_type: str, level: str | None) -> bool:
    """Whether the gate account takes the spread steps: ``margin`` at ``option_level_3``."""
    return account_type == "margin" and level == OPTION_LEVEL_3


class SpreadSection:
    """The spread steps, each run by its rule in ``spreads.SPREAD_RULES``."""

    def __init__(  # noqa: PLR0913 -- the run's desk, client, gate and clock, and the picked legs
        self,
        desk: OrderDesk,
        *,
        client: Client,
        gate: Gate,
        clock: Clock,
        legs: Mapping[SpreadLegs, tuple[Pick, Pick]],
        multilegs: Mapping[SpreadLegs, OptionTickSchedule | None],
    ) -> None:
        """Build the section on the legs the run picked.

        Args:
            desk: The run's order desk.
            client: The run's client, every order through the run's approval gate.
            gate: The run's approval gate, whose refusing window a refused spread's call runs in.
            clock: The run's clock, which the spread's reads wait on.
            legs: The bought and sold legs each step sending them sends; a step whose legs
                weren't picked is skipped as not picked.
            multilegs: The chain's multi-leg tick schedule each step sending those legs is
                priced on.
        """
        self._desk = desk
        self._client = client
        self._gate = gate
        self._clock = clock
        self._legs = legs
        self._multilegs = multilegs
        self._control: Spread | None = None

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Each spread step's runner."""
        return dict.fromkeys(SPREAD_RULES, self._run_spread)

    def planners(self) -> dict[Step, Callable[[Step], Plan]]:
        """Each spread step's planner, for the confirmation screen.

        A planner calls the pricing half its step's runner calls, on quotes read now, and leaves
        the checks of the run's state (nothing open, the control's result, the session, the
        settled cash) to the step.
        """
        return dict.fromkeys(SPREAD_RULES, self._plan_spread)

    def _plan_spread(self, step: Step) -> Plan:
        rule = SPREAD_RULES[step]

        def figures() -> tuple[Decimal, Decimal]:
            self._check_allowed()
            return self._figures(rule, self._picked(rule))

        return plan_of(step, figures)

    def _run_spread(self, step: Step) -> Outcome:
        rule = SPREAD_RULES[step]
        leg_ids = self._leg_ids(rule)
        waits = rule.order is SpreadOrder.AFTER_CONTROL
        if waits and not (self._control is not None and self._control.answered):
            self._desk.skip(CONTROL_NOT_RESTED)
        if rule.library_refuses:
            return self._refused(step, rule, leg_ids)
        found = self._order(step, rule, leg_ids)
        if rule.order is SpreadOrder.CONTROL:
            self._control = found
        return found.outcome

    def _leg_ids(self, rule: SpreadRule) -> tuple[str, str]:
        """The two legs' option ids; a skip unless the account takes spreads and none is open."""
        self._check_allowed()
        self._desk.check_none_open()
        return self._picked(rule)

    def _check_allowed(self) -> None:
        """Skip the step unless the gate account takes spreads."""
        account_type, level = self._desk.gate_account.type, self._desk.options_level
        if not spreads_allowed(account_type, level):
            shown = level or NO_OPTIONS_LEVEL
            self._desk.skip(
                f"gate account not margin at {OPTION_LEVEL_3} ({account_type}, {shown})"
            )

    def _picked(self, rule: SpreadRule) -> tuple[str, str]:
        """The two legs' option ids the run picked; a skip when either wasn't picked."""
        picked = self._legs.get(rule.legs)
        if picked is None:
            self._desk.skip(f"{NO_USABLE_CONTRACT}: {NOT_PICKED}")
        bought, sold = picked
        return self._usable(bought), self._usable(sold)

    def _usable(self, pick: Pick) -> str:
        if pick.value is None:
            self._desk.skip(pick.why)
        return pick.value

    def _order(self, step: Step, rule: SpreadRule, leg_ids: tuple[str, str]) -> Spread:
        """Place the spread at its rule's price on quotes read again, skipped above its cap."""
        self._desk.check_session(step)
        price, most = self._figures(rule, leg_ids)
        self._desk.check_cash(most)
        number = self._desk.gate_account.number
        placed = self._desk.place_spread(
            step,
            most,
            lambda: self._client.order_option_debit_spread(
                rule.symbol, 1, price, spread=_legs(leg_ids), account_number=number
            ),
        )
        return self._rest(step, placed, price)

    def _refused(self, step: Step, rule: SpreadRule, leg_ids: tuple[str, str]) -> Outcome:
        """Call the spread the library should refuse, on approval, with no order request let out.

        Returns:
            :data:`LIBRARY_REFUSED` on the library's refusal (``spreads.library_refused``);
            ``declined`` on any answer but approval. Any other error stops the run on its kind,
            and a return stops it with :data:`REFUSED_SPREAD_ANSWERED`: the refusing window let
            no order request out either way.
        """
        bought_id, sold_id = leg_ids
        self._desk.check_session(step)
        price, most = self._figures(rule, leg_ids)
        self._desk.check_cash(most)
        self._desk.check_terminal(step)
        shown = (
            f"call: {SPREAD_METHOD}({rule.symbol}, quantity 1, price {price:f}, "
            f"buy to open {bought_id}, sell to open {sold_id})"
        )
        screen = Screen(step.name, self._desk.gate_account, most, Ending.NO_CANCEL)
        # Not through the desk's send: its window lets the approved request out, and this step
        # expects the library to raise before sending, so the call runs in a refusing window.
        if not self._gate.ask(note_screen([shown, REFUSAL_NOTE], screen)):
            return DECLINED
        number = self._desk.gate_account.number
        try:
            with self._gate.refusing():
                self._client.order_option_debit_spread(
                    rule.symbol, 1, price, spread=_legs(leg_ids), account_number=number
                )
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            if library_refused(exc):
                return Outcome(LIBRARY_REFUSED)
            self._desk.stop_with_nothing_open(step, exc)
        return self._desk.stop(step, REFUSED_SPREAD_ANSWERED)

    def _figures(self, rule: SpreadRule, leg_ids: tuple[str, str]) -> tuple[Decimal, Decimal]:
        """A spread's pricing half: its rule's price on quotes read now, and its cost.

        The cap is checked here for every spread, and for the SPX pairs at the pick as well:
        quotes that move between the two change the price sent. A price a schedule gives no
        tick at is skipped, since the most a re-price may cost isn't known there.
        """
        bought_id, sold_id = leg_ids
        bought, bought_quote = self._desk.option_quote(bought_id)
        sold, sold_quote = self._desk.option_quote(sold_id)
        quote = spread_quote(bought_quote, sold_quote)
        multileg = self._multilegs.get(rule.legs)
        price = rule.price(quote, SpreadTicks.of(bought=bought, sold=sold, multileg=multileg))
        if isinstance(price, str):
            self._desk.skip(price)
        self._desk.check_far(PriceSide.BELOW, price, quote)
        most = most_spread(price, bought, sold, multileg)
        if most is None:
            self._desk.skip(NO_TICK)
        if most > rule.cap:
            self._desk.skip(OVER_CAP.format(cap=rule.cap))
        return price, most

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
            lambda: self._desk.stopping(
                step.name, lambda: self._client.get_option_order_info(order_id)
            ),
        )
        if isinstance(watched, SpreadRead):
            state = _state(watched.order)
            if state in FILLED_STATES:
                self._desk.surprise(step, state)
            self._desk.ledger.still_open.remove(step.name)
            return closed_by_robinhood(step, state, watched.kept)
        after = self._desk.cancel_option(step, order_id)
        kept = price_kept(sent, placed.price, after.price)
        return after_cancel(step, watched, _state(after), kept)


def _legs(leg_ids: tuple[str, str]) -> list[Mapping[str, object]]:
    """A spread's two legs as the order method takes them: the first bought, the second sold."""
    bought_id, sold_id = leg_ids
    return [
        {"option_id": bought_id, "effect": "open", "action": "buy", "ratio_quantity": 1},
        {"option_id": sold_id, "effect": "open", "action": "sell", "ratio_quantity": 1},
    ]


def _state(order: OptionOrder) -> OrderState:
    return order_state(order.state, order.processed_quantity)
