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
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NoReturn, Protocol, TypeVar

from greenrobin_stocks import (
    Client,
    CryptoOrder,
    CurrencyPair,
    FullLoginRequiredError,
    NoCryptoAccountError,
)
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.output import (
    DECLINED,
    PARKED,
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
    most_by_dollar,
    most_limit,
    step_price,
)
from tests.integration.final_gate.steps import (
    CRYPTO_LIMIT_BUY,
    CRYPTO_ROUND_TRIP,
    NO_CRYPTO_ACCOUNT_CHECK,
    Step,
)

RAISED_BEFORE_SENDING: Final = "raised before sending"
NOT_APPLICABLE: Final = Outcome("not applicable, crypto account exists", Ran.RULED_OUT)
ACCOUNT_NOT_READ: Final = "crypto account not read"
NO_CRYPTO_ACCOUNT_ANSWERED: Final = "order answer without a crypto account"
"""The stop's cause when the no-crypto-account check's call returns: the library sent an
order, or claims it did."""

ORDER_METHOD: Final = "order_buy_crypto_limit"
"""The method the no-crypto-account check calls, which its screen names."""

_ONE: Final = Decimal(1)

_T = TypeVar("_T")


class OrderRun(Protocol):
    """The run's safeguards and order machinery, as the crypto section uses them.

    Each method that refuses raises the run's own skip, decline or stop, which the run turns
    into the step's line or the end of its order section.
    """

    @property
    def account_type(self) -> str:
        """The gate account's type, which every approval screen shows."""
        ...

    @property
    def account_number(self) -> str:
        """The gate account's number, which every approval screen masks."""
        ...

    @property
    def other_numbers(self) -> tuple[str, ...]:
        """The listing's other account numbers, which every approval screen masks too."""
        ...

    def skip(self, reason: str) -> NoReturn:
        """Skip the step with ``reason``."""
        ...

    def stop(self, step: Step, cause: str) -> NoReturn:
        """Stop the run at ``step`` for ``cause``."""
        ...

    def stop_on(self, step: Step, exc: Exception) -> NoReturn:
        """Stop the run at ``step`` on what an order call raised, with nothing left open."""
        ...

    def skip_unless_read(self, fetch: Callable[[], _T], what: str) -> _T:
        """Return ``fetch()``, or skip the step as ``<what> not read, <error kind>``."""
        ...

    def check_far(self, side: PriceSide, price: Decimal, quote: Quote) -> None:
        """Skip the step unless ``price`` is far enough from ``quote`` on ``side``."""
        ...

    def check_cash(self, most: Decimal) -> None:
        """Skip the step unless the gate account's settled cash covers ``most``."""
        ...

    def check_terminal(self, step: Step) -> None:
        """Stop the run at its first prompt when the owner's input isn't a terminal."""
        ...

    def rest(
        self,
        step: Step,
        most: Decimal,
        place: Callable[[], CryptoOrder | None],
        cancel: Callable[[str], object],
        reread: Callable[[str], CryptoOrder],
    ) -> str:
        """Place a resting order on approval, cancel it at once and confirm the cancel."""
        ...

    def round_trip(
        self,
        step: Step,
        most: Decimal,
        buy: Callable[[], CryptoOrder | None],
        sell: Callable[[Decimal], CryptoOrder | None],
        reread: Callable[[str], CryptoOrder],
    ) -> str:
        """Buy on approval, wait for the fill, then sell exactly the filled quantity."""
        ...


@dataclass(frozen=True)
class _Terms:
    price_increment: Decimal
    quantity_step: Decimal
    smallest: Decimal


def _terms(pair: CurrencyPair) -> _Terms | None:
    found = (pair.min_order_price_increment, pair.min_order_quantity_increment, pair.min_order_size)
    increment, step, smallest = found
    if increment is None or step is None or smallest is None:
        return None
    if min(increment, step, smallest) <= 0:
        return None
    return _Terms(increment, step, smallest)


class CryptoSection:
    """Runs the crypto rows of the step table, deciding from the crypto account read."""

    def __init__(self, run: OrderRun, *, client: Client, gate: Gate, pair: str) -> None:
        """Run the crypto rows on ``client`` through ``run``'s safeguards.

        Args:
            run: The run's safeguards and order machinery.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
            pair: The crypto pair's asset code, as the person running the tool named it.
        """
        self._run = run
        self._client = client
        self._gate = gate
        self._pair = pair
        self._has_account = False
        self._unread: str | None = None

    def runners(self) -> dict[Step, Callable[[Step], str | Outcome]]:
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

    def _no_crypto_account_check(self, step: Step) -> str | Outcome:
        try:
            account = self._client.load_crypto_profile()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            self._unread = f"{ACCOUNT_NOT_READ}, {error_kind(exc)}"
            self._run.skip(self._unread)
        if account is not None:
            self._has_account = True
            return NOT_APPLICABLE
        terms, quote = self._market()
        price = self._far_price(quote, terms)
        most = most_limit(price, terms.smallest)
        self._run.check_cash(most)
        self._run.check_terminal(step)
        screen = Screen(
            step.name,
            self._run.account_type,
            self._run.account_number,
            most,
            cancel_at_once=False,
            others=self._run.other_numbers,
        )
        call = OrderCall(ORDER_METHOD, self._pair, terms.smallest, price)
        if not self._gate.ask(call_screen(call, screen)):
            return DECLINED
        try:
            with self._gate.refusing():
                self._client.order_buy_crypto_limit(self._pair, terms.smallest, price)
        except NoCryptoAccountError:
            return RAISED_BEFORE_SENDING
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            self._run.stop_on(step, exc)
        return self._run.stop(step, NO_CRYPTO_ACCOUNT_ANSWERED)

    def _limit_buy(self, step: Step) -> str | Outcome:
        if not self._account_exists():
            return PARKED
        terms, quote = self._market()
        price = self._far_price(quote, terms)
        most = most_limit(price, terms.smallest)
        self._run.check_cash(most)
        client = self._client
        return self._run.rest(
            step,
            most,
            lambda: client.order_buy_crypto_limit(self._pair, terms.smallest, price),
            client.cancel_crypto_order,
            client.get_crypto_order_info,
        )

    def _round_trip(self, step: Step) -> str | Outcome:
        if not self._account_exists():
            return PARKED
        terms, quote = self._market()
        if quote.ask is None:
            self._run.skip(NO_QUOTE)
        most = most_by_dollar(_ONE, terms.quantity_step, quote.ask)
        self._run.check_cash(most)
        client = self._client
        return self._run.round_trip(
            step,
            most,
            lambda: client.order_buy_crypto_by_price(self._pair, _ONE),
            lambda quantity: client.order_sell_crypto_by_quantity(self._pair, quantity),
            client.get_crypto_order_info,
        )

    def _account_exists(self) -> bool:
        if self._unread is not None:
            self._run.skip(self._unread)
        return self._has_account

    def _market(self) -> tuple[_Terms, Quote]:
        pair = self._run.skip_unless_read(
            lambda: self._client.get_crypto_info(self._pair), "crypto pair"
        )
        terms = _terms(pair)
        if terms is None:
            self._run.skip(NO_QUOTE)
        found = self._run.skip_unless_read(
            lambda: self._client.get_crypto_quote(self._pair), "crypto quote"
        )
        return terms, Quote(found.bid_price, found.ask_price)

    def _far_price(self, quote: Quote, terms: _Terms) -> Decimal:
        price = step_price(PriceSide.BELOW, quote, terms.price_increment)
        if isinstance(price, str):
            self._run.skip(price)
        self._run.check_far(PriceSide.BELOW, price, quote)
        return price
