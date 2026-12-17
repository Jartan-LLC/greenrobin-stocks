"""The final-gate tool's crypto section: a check without a crypto account, the orders with one.

The crypto account read alone decides, since the tool keeps nothing between runs. With no
crypto account, the no-crypto-account check (#90) takes every safeguard on the crypto limit buy
a library without that fix would send, then shows the call itself: the fixed library builds no
request to show.
On the owner's approval it calls the method with the gate refusing every order request, so the
library raising its no-crypto-account error before sending is the proof, and anything else
stops the run. The crypto orders then read ``parked``. With a crypto account, the crypto limit
buy rests far from the market and is cancelled at once, and the $1 buy is sold back by the
quantity it filled. When the account read fails, all three rows skip with its error kind: the
read proved neither, and ``parked`` would say there is no account. Crypto orders take no
account number; their settled-cash check reads the gate account.

The limit buy's price and cost come from one pricing half, :meth:`CryptoSection._limit_figures`,
and the round trip's cost from another, :meth:`CryptoSection._round_trip_cost`. Each runner calls
its half before its cash check, and its planner calls it for the confirmation screen
(:meth:`CryptoSection.planners`) whether or not the account exists, which the step decides.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NoReturn

from greenrobin_stocks import (
    Client,
    CryptoCurrencyPair,
    FullLoginRequiredError,
    NoCryptoAccountError,
)
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.confirmation import Figures, Plan, plan_of
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.orders import OrderDesk
from tests.integration.final_gate.output import (
    DECLINED,
    PARKED,
    RAISED_BEFORE_SENDING,
    Ending,
    OrderCall,
    Outcome,
    Ran,
    Screen,
    call_screen,
    error_kind,
)
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    PriceSide,
    Quote,
    most_crypto_by_dollar,
    most_limit,
    step_price,
)
from tests.integration.final_gate.steps import (
    CRYPTO_LIMIT_BUY,
    CRYPTO_ROUND_TRIP,
    NO_CRYPTO_ACCOUNT_CHECK,
    Step,
)

NOT_APPLICABLE: Final = Outcome("not applicable, crypto account exists", Ran.RULED_OUT)
ACCOUNT_NOT_READ: Final = "crypto account not read"
NO_CRYPTO_ACCOUNT_ANSWERED: Final = "order answer without a crypto account"
"""The stop's cause when the no-crypto-account check's call returns: the library sent an
order, or claims it did."""

ORDER_METHOD: Final = "order_buy_crypto_limit"
"""The method the no-crypto-account check calls, which its screen names."""

_ONE: Final = Decimal(1)


@dataclass(frozen=True)
class _Terms:
    price_increment: Decimal
    quantity_step: Decimal
    smallest: Decimal


def _terms(pair: CryptoCurrencyPair) -> _Terms | None:
    found = (pair.min_order_price_increment, pair.min_order_quantity_increment, pair.min_order_size)
    increment, step, smallest = found
    if increment is None or step is None or smallest is None:
        return None
    if min(increment, step, smallest) <= 0:
        return None
    return _Terms(increment, step, smallest)


class CryptoSection:
    """Runs the crypto rows of the step table, deciding from the crypto account read."""

    def __init__(self, desk: OrderDesk, *, client: Client, gate: Gate, pair: str) -> None:
        """Run the crypto rows on ``client`` through ``desk``'s safeguards.

        Args:
            desk: The run's order desk.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
            pair: The crypto pair's asset code, as the person running the tool named it.
        """
        self._desk = desk
        self._client = client
        self._gate = gate
        self._pair = pair
        self._has_account = False
        self._unread: str | None = None

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Give each crypto row's runner, which returns the row's outcome.

        Returns:
            The no-crypto-account check, the crypto limit buy and the crypto round trip, by
            row.
        """
        return {
            NO_CRYPTO_ACCOUNT_CHECK: self._no_crypto_account_check,
            CRYPTO_LIMIT_BUY: self._limit_buy,
            CRYPTO_ROUND_TRIP: self._round_trip,
        }

    def planners(self) -> dict[Step, Callable[[Step], Plan]]:
        """Each crypto order step's planner, for the confirmation screen.

        A planner calls the pricing half its step's runner calls, on reads made now, and leaves
        the checks of the run's state (the crypto account, the settled cash) to the step. The
        no-crypto-account check has none: its call runs in a refusing window and sends nothing.
        """
        return {CRYPTO_LIMIT_BUY: self._plan_limit_buy, CRYPTO_ROUND_TRIP: self._plan_round_trip}

    def _plan_limit_buy(self, step: Step) -> Plan:
        def figures() -> Figures:
            _, price, most = self._limit_figures()
            return price, most

        return plan_of(step, figures)

    def _plan_round_trip(self, step: Step) -> Plan:
        return plan_of(step, lambda: (None, self._round_trip_cost()))

    def _no_crypto_account_check(self, step: Step) -> Outcome:

        def unread(exc: Exception) -> NoReturn:
            self._unread = f"{ACCOUNT_NOT_READ}, {error_kind(exc)}"
            self._desk.skip(self._unread)

        account = attempt(self._client.load_crypto_profile, unread)
        if account is not None:
            self._has_account = True
            return NOT_APPLICABLE
        terms, price, most = self._limit_figures()
        self._desk.check_cash(most)
        self._desk.check_terminal(step)
        screen = Screen(
            step.name,
            self._desk.gate_account,
            most,
            Ending.NO_CANCEL,
        )
        call = OrderCall(ORDER_METHOD, self._pair, terms.smallest, price)
        # Not through send_once: its window lets the approved request out, and this check
        # expects the library to raise before sending, so the call runs in a refusing window.
        if not self._gate.ask(call_screen(call, screen)):
            return DECLINED
        try:
            with self._gate.refusing():
                self._client.order_buy_crypto_limit(self._pair, terms.smallest, price)
        except NoCryptoAccountError:
            return Outcome(RAISED_BEFORE_SENDING)
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            self._desk.stop_with_nothing_open(step, exc)
        return self._desk.stop(step, NO_CRYPTO_ACCOUNT_ANSWERED)

    def _limit_buy(self, step: Step) -> Outcome:
        if not self._account_exists():
            return PARKED
        terms, price, most = self._limit_figures()
        self._desk.check_cash(most)
        client = self._client
        return self._desk.rest(
            step,
            most,
            lambda: client.order_buy_crypto_limit(self._pair, terms.smallest, price),
            client.cancel_crypto_order,
            client.get_crypto_order_info,
        )

    def _round_trip(self, step: Step) -> Outcome:
        if not self._account_exists():
            return PARKED
        most = self._round_trip_cost()
        self._desk.check_cash(most)
        client = self._client
        return self._desk.round_trip(
            step,
            most,
            lambda: client.order_buy_crypto_by_price(self._pair, _ONE),
            lambda quantity: client.order_sell_crypto_by_quantity(self._pair, quantity),
            client.get_crypto_order_info,
        )

    def _account_exists(self) -> bool:
        if self._unread is not None:
            self._desk.skip(self._unread)
        return self._has_account

    def _limit_figures(self) -> tuple[_Terms, Decimal, Decimal]:
        """The limit buy's pricing half: the pair's terms, its price far below the quote read
        now, and its cost, the smallest order at that price.

        Skipped without a quote or when the price is near the market.
        """
        terms, quote = self._market()
        price = self._far_price(quote, terms)
        return terms, price, most_limit(price, terms.smallest)

    def _round_trip_cost(self) -> Decimal:
        """The round trip's pricing half: the most its $1 market buy can cost at the ask read now.

        That is the quantity the library builds at that ask, at the price it builds there, the ask
        with Robinhood's 1% collar. The library reads the quote again for the order, so the body's
        price times its quantity can differ by the quote's move between the two reads. Skipped
        without an ask.
        """
        terms, quote = self._market()
        if quote.ask is None:
            self._desk.skip(NO_QUOTE)
        return most_crypto_by_dollar(_ONE, terms.quantity_step, quote.ask, terms.price_increment)

    def _market(self) -> tuple[_Terms, Quote]:
        pair = self._desk.skip_unless_read(
            lambda: self._client.get_crypto_info(self._pair), "crypto pair"
        )
        terms = _terms(pair)
        if terms is None:
            self._desk.skip(NO_QUOTE)
        found = self._desk.skip_unless_read(
            lambda: self._client.get_crypto_quote(self._pair), "crypto quote"
        )
        return terms, Quote(found.bid_price, found.ask_price)

    def _far_price(self, quote: Quote, terms: _Terms) -> Decimal:
        price = step_price(PriceSide.BELOW, quote, terms.price_increment)
        if isinstance(price, str):
            self._desk.skip(price)
        self._desk.check_far(PriceSide.BELOW, price, quote)
        return price
