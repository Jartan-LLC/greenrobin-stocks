"""The single-leg option steps: the equity option buy, the XSP orders and the option reads.

Each order is priced far from the option's quote, read just before it, on its tick schedule,
capped at ``COST_CAP`` at its send since a quote may have moved since the pick, and placed
through the order desk. The XSP orders after the first run only while no order of the run is
open and no round trip unfinished. The read-only option checks place nothing, so a failed read
is the step's line and the run goes on.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Final

from greenrobin_stocks import (
    Client,
    OptionInstrument,
    OptionOrder,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate import option_reads
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.option_reads import Contract, contract_of
from tests.integration.final_gate.orders import (
    OnRefusal,
    OrderDesk,
    OrderKind,
    Skip,
    state_of_order,
)
from tests.integration.final_gate.output import (
    Ending,
    Outcome,
    failed,
)
from tests.integration.final_gate.picks import (
    COST_CAP,
    OVER_CAP,
    Pick,
)
from tests.integration.final_gate.safeguards import (
    WAITING_WORDS,
    OrderState,
    PriceSide,
    most_option,
    option_price,
    required_id,
)
from tests.integration.final_gate.spreads import (
    STATE_WAIT_SECONDS,
    read_while,
    state_word,
)
from tests.integration.final_gate.steps import (
    EQUITY_OPTION_BUY,
    INDEX_CHAIN,
    OPTION_FINDER,
    OPTION_MARKET_DATA,
    OPTION_ORDER_FILTER,
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    Step,
)

XSP_INCOMPLETE: Final = "XSP option's contract incomplete"
_ONE: Final = Decimal(1)


class OptionSection:
    """The single-leg option steps, each on the gate account through the order desk."""

    def __init__(  # noqa: PLR0913 -- the desk, the client, the clock and the picks the steps send
        self,
        desk: OrderDesk,
        *,
        client: Client,
        clock: Clock,
        number: str,
        numbers: Sequence[str],
        option: Pick,
        xsp_pick: Pick,
        xsp: OptionInstrument | None,
    ) -> None:
        """Place on ``desk`` through ``client``, on the gate account ``number``.

        Args:
            desk: The run's order desk.
            client: The run's client, every non-GET request through the gate.
            clock: The clock the XSP orders' waits read.
            number: The gate account's number, which every order takes.
            numbers: The gate account's number, then the login's other accounts' numbers,
                which the account-filter check reads.
            option: The equity option's pick.
            xsp_pick: The XSP option's pick.
            xsp: The XSP option's record, or ``None`` when none was read.
        """
        self._desk = desk
        self._client = client
        self._clock = clock
        self._number = number
        self._numbers = numbers
        self._option = option
        self._xsp_pick = xsp_pick
        self._xsp = xsp
        self._option_orders = OrderKind(client.cancel_option_order, client.get_option_order_info)

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Each step's runner."""
        return {
            EQUITY_OPTION_BUY: self._equity_option_buy,
            OPTION_MARKET_DATA: self._market_data_batches,
            OPTION_FINDER: self._finder_by_strike,
            INDEX_CHAIN: self._index_chain,
            OPTION_ORDER_FILTER: self._order_account_filter,
            XSP_BUY: self._xsp_buy,
            XSP_CONTRACT_BUY: self._xsp_contract_buy,
            XSP_QUANTITY_BUY: self._xsp_quantity_buy,
            XSP_STOP_LIMIT_BUY: self._xsp_stop_limit_buy,
        }

    def _equity_option_buy(self, step: Step) -> Outcome:
        return self._option_buy(step, self._usable(self._option))

    def _xsp_buy(self, step: Step) -> Outcome:
        option_id = self._xsp_ready()
        price, most = self._far_option_order(step, option_id, PriceSide.BELOW)
        return self._xsp_rest(
            step,
            most,
            lambda: self._client.order_buy_option_limit_by_id(
                option_id, 1, "open", "debit", price, account_number=self._number
            ),
            on_refusal=OnRefusal.ENDS_SECTION,
        )

    def _option_buy(self, step: Step, option_id: str) -> Outcome:
        price, most = self._far_option_order(step, option_id, PriceSide.BELOW)
        return self._desk.rest_order(
            step,
            most,
            lambda: self._client.order_buy_option_limit_by_id(
                option_id, 1, "open", "debit", price, account_number=self._number
            ),
            self._option_orders,
        )

    def _xsp_rest(
        self,
        step: Step,
        most: Decimal,
        place: Callable[[], OptionOrder | None],
        *,
        on_refusal: OnRefusal = OnRefusal.STOPS,
    ) -> Outcome:
        """Rest an XSP order as :meth:`_rest` does, after waiting out its waiting states.

        Any open state rests; the line names the word the re-read before the cancel found.
        """
        screen = self._desk.screen(step, most, Ending.AT_ONCE)
        order = self._desk.place(step, screen, place, on_refusal=on_refusal)
        order_id = required_id(order.id)
        order = read_while(
            self._clock,
            order,
            lambda: self._desk.stopping(
                step.name, lambda: self._client.get_option_order_info(order_id)
            ),
            WAITING_WORDS,
            STATE_WAIT_SECONDS,
        )
        state = state_of_order(order)
        if state is not OrderState.OPEN:
            raise self._desk.record_surprise(step, state)
        found = self._desk.cancel_order(step, order_id, self._option_orders)
        return Outcome(f"rested (state {state_word(found)}), cancel confirmed")

    # The XSP orders after the first. Once the first is taken, index options are enabled, so a
    # later single-leg order's 4xx refusal stops the run, except for the "1.0" quantity buy: it
    # asks whether Robinhood takes a form, and the refusal is the answer.

    def _xsp_contract_buy(self, step: Step) -> Outcome:
        return self._xsp_buy_by_contract(step, 1)

    def _xsp_quantity_buy(self, step: Step) -> Outcome:
        # A whole quantity written with a decimal point, which the library sends as written.
        return self._xsp_buy_by_contract(step, "1.0", on_refusal=OnRefusal.IS_ANSWER)

    def _xsp_buy_by_contract(
        self, step: Step, quantity: int | str, *, on_refusal: OnRefusal = OnRefusal.STOPS
    ) -> Outcome:
        option_id = self._xsp_ready()
        contract = self._xsp_contract()
        price, most = self._far_option_order(step, option_id, PriceSide.BELOW)
        return self._xsp_rest(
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
            on_refusal=on_refusal,
        )

    def _xsp_stop_limit_buy(self, step: Step) -> Outcome:
        option_id = self._xsp_ready()
        contract = self._xsp_contract()
        # As the stock stop-limit buy: the limit equals the stop, far above the ask.
        stop, most = self._far_option_order(step, option_id, PriceSide.ABOVE)
        return self._xsp_rest(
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
        )

    def _xsp_ready(self) -> str:
        self._desk.check_none_open()
        return self._usable(self._xsp_pick)

    def _xsp_contract(self) -> Contract:
        if self._xsp is None:
            raise Skip(self._xsp_pick.why)
        contract = contract_of(self._xsp)
        if contract is None:
            raise Skip(XSP_INCOMPLETE)
        return contract

    @staticmethod
    def _usable(pick: Pick) -> str:
        if pick.value is None:
            raise Skip(pick.why)
        return pick.value

    def _far_option_order(
        self, step: Step, option_id: str, side: PriceSide
    ) -> tuple[Decimal, Decimal]:
        self._desk.check_session(step)
        instrument, quote = self._desk.option_quote(option_id)
        price = option_price(side, quote, instrument.min_ticks)
        if isinstance(price, str):
            raise Skip(price)
        self._desk.check_far(side, price, quote)
        most = most_option(price, _ONE, instrument.trade_value_multiplier)
        # An option named by id was never picked, and a picked one's quote may have moved.
        if most > COST_CAP:
            raise Skip(OVER_CAP.format(cap=COST_CAP))
        self._desk.check_cash(most)
        return price, most

    # The read-only option checks: each places nothing, so a failed read doesn't stop the run.

    def _market_data_batches(self, step: Step) -> Outcome:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.market_data_batches(self._client, contract))

    def _finder_by_strike(self, step: Step) -> Outcome:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.finder_by_strike(self._client, contract))

    def _index_chain(self, step: Step) -> Outcome:
        contract = self._xsp_contract()
        return self._option_read(lambda: option_reads.index_chain(self._client, contract))

    def _order_account_filter(self, step: Step) -> Outcome:
        return self._option_read(
            lambda: option_reads.order_account_filter(self._client, self._numbers)
        )

    @staticmethod
    def _option_read(read: Callable[[], str]) -> Outcome:
        return Outcome(attempt(read, failed))
