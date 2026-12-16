"""The final gate's official Crypto Trading API section, on the owner's key file.

The first step loads the key file from its default place, beside the stored session, through
the live suite's loader; without one, or with one the library can't load, every step skips
with the reason. The pair is ``--crypto-pair`` quoted in USD. A v1 limit buy of the pair's
``min_order_size`` rests at most half the bid, and while it rests a second order reuses its
client order id and the order list is read with v2's ``state`` filter. The resting order is
then cancelled and read back until it is cancelled. Then one stop-loss buy per time in force,
its stop at least one and a half times the ask, each cancelled at once. Then a v2 limit buy of the
same size and price, placed through ``post_crypto_api_raw`` with the account's number in its
query, its screen and reason line showing that number as ``{API}``, and cancelled at once through
the same method on v2's cancel path. Then the cookies ``trading.robinhood.com`` set during the
section, and the owner's orders counted by state.

Each order shows its request on its own approval screen and is sent only on the typed approval word,
signed again right after it through the library's public ``sign_crypto_api_request``
(``restamp_signed``), since the official API rejects a timestamp more than 30 seconds old
(Robinhood's Crypto Trading API documentation, https://docs.robinhood.com/crypto/trading/); from
that word on it counts as possibly open, until its cancel is read back. A refusal of the second
order or of a stop-loss buy (``refusals.refuses_the_request``) is the answer its step asks for; one
of the limit buy leaves its step's question open. One of the raw v2 limit buy, whose 4xx meaning is
unchecked live, stops the run with the order listed still open and its question open, as a 5xx
does, and each stop on that send says to check the app. An order that sent
nothing, the library raising before its approval or its approved send never connecting, skips its
step, which then keeps the passing tag in place. Any other failure after an order's request went
out, a cancel that fails, or an order found in a state other than ``open`` before its cancel stops
the run, the order listed still open. The raw v2 limit buy is the exception to the last: v2's first
state and the v1 read of a v2 order are unchecked live, so it is cancelled unless its read before
the cancel finds it ended or filled, and its line names any other state it was answered or read in
and a read that failed. Step lines hold no key, signature, account number, order id or cookie value:
a cancel's reply is named by its content type and its JSON keys, a cookie by its domain and name.
The raw v2 limit buy's stops name the client order id the gate made for it, so the owner can find an
order whose exchange id never came.

A limit buy's price and cost come from one pricing half,
:meth:`CryptoTradingApiSection._limit_figures`, which the limit buy and the raw v2 limit buy call,
and a stop-loss buy's from another, :meth:`CryptoTradingApiSection._stop_figures`. Each runner
calls its half before its buying-power read, and its planner calls it for the confirmation screen
(:meth:`CryptoTradingApiSection.planners`); the duplicate plans the limit buy's figures, since it
resends that order. The planners' official reads come before the limit buy, so each cookie they
set is kept for the cookie check.
"""

import collections
import enum
import functools
import uuid
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, NoReturn, TypeVar, cast
from urllib.parse import quote_plus, urlencode

import httpx2

from greenrobin_stocks import (
    Client,
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiOrder,
    CryptoApiTradingPair,
)
from greenrobin_stocks._core.clock import Clock
from greenrobin_stocks._crypto_trading_api.order_vocabulary import ORDER_STATES, TIMES_IN_FORCE
from tests.integration.cases.crypto_trading_api import loads_owner_keys
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.confirmation import Figures, Plan, plan_of
from tests.integration.final_gate.gate import Gate, window_approved
from tests.integration.final_gate.orders import OrderDesk
from tests.integration.final_gate.output import (
    DECLINED,
    CancelledBy,
    Ending,
    Outcome,
    Screen,
    error_kind,
    failed,
    skipped,
)
from tests.integration.final_gate.refusals import (
    is_refusal,
    refuses_the_request,
)
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    PriceSide,
    Quote,
    covers,
    far_enough,
    most_limit,
    step_price,
)
from tests.integration.final_gate.sending import NotSent, send_once
from tests.integration.final_gate.steps import (
    CRYPTO_API_CANCEL,
    CRYPTO_API_COOKIES,
    CRYPTO_API_DUPLICATE,
    CRYPTO_API_LIMIT_BUY,
    CRYPTO_API_ORDER_STATES,
    CRYPTO_API_RAW_LIMIT_BUY,
    CRYPTO_API_STATE_FILTER,
    CRYPTO_API_STOPS,
    POLL_SECONDS,
    Step,
)

QUOTE_CODE: Final = "USD"
NO_KEY_FILE: Final = "no key file"
KEY_FILE_NOT_LOADED: Final = "key file not loaded"
NO_ORDER_RESTING: Final = "no order resting"
BUYING_POWER_SHORT: Final = "crypto buying power short"
MAY_HAVE_BEEN_PLACED: Final = "may have been placed"
CHECK_THE_APP: Final = "check the app"
ORDER_NOT_SENT: Final = "order not sent"
FILTERED_STATES: Final = ("open", "partially_filled")
"""The ``state`` filters read while the limit buy rests, in order."""
APP_HOST: Final = "api.robinhood.com"
"""The app session's host: a cookie whose domain matches it would ride on its requests."""
OFFICIAL_API_HOST: Final = "trading.robinhood.com"
"""The official Crypto Trading API's host: only a signed request to it is restamped."""
V2_ORDERS_PATH: Final = "/api/v2/crypto/trading/orders/"
"""v2's order path, as Robinhood publishes it: the raw step places on it and cancels under it."""
RAW_TIME_IN_FORCE: Final = "gtc"
"""The raw v2 limit buy's time in force: it rests until its cancel."""
API_ACCOUNT_LABEL: Final = "API"
"""The label every screen and reason line shows the official API account's number as, once read."""
NO_API_ACCOUNT_NUMBER: Final = "crypto API account number not read"
NO_ORDER_ID: Final = "answer holds no usable order id"
OTHER_CLIENT_ORDER_ID: Final = "answer doesn't name the client order id sent"

# As the run waits for its own cancels.
_CANCEL_WAIT_SECONDS: Final = 60
_OPEN: Final = "open"
_CANCELLED: Final = "canceled"
_FILLED: Final = "filled"
_BOUGHT: Final = frozenset({_FILLED, "partially_filled"})
"""The states in which the order bought crypto, a round trip to sell back."""
_ENDED: Final = frozenset({_CANCELLED, _FILLED, "failed"})
"""The states in which the order is no longer open, as the library lists them."""

_T = TypeVar("_T")
_CookieKey = tuple[str, str, str]
_Cookies = dict[_CookieKey, tuple[str | None, int | None]]


def restamp_signed(request: httpx2.Request, client: Client) -> None:
    """Sign an official API request again at the client's clock: its timestamp and signature.

    ``Client.sign_crypto_api_request`` signs the request's method, its raw path with the query as
    sent, and its body bytes, with the client's keys; nothing else of the request changes. A built
    request's raw path is already in httpx2's form, so the signature is the one the library's own
    send would set at that moment. A request without ``x-signature``, or to another host, is left
    as it is.

    Args:
        request: The request the gate holds, as the library built it.
        client: The run's client, holding the keys and the clock.

    Raises:
        CryptoApiKeysMissingError: The request is signed and the client holds no keys.
    """
    if "x-signature" not in request.headers or request.url.host != OFFICIAL_API_HOST:
        return
    signed = client.sign_crypto_api_request(
        request.method, request.url.raw_path.decode("ascii"), body=request.content
    )
    for name in ("x-timestamp", "x-signature"):
        request.headers[name] = signed[name]


def reply_shape(response: httpx2.Response | None) -> str:
    """Name a cancel's reply by its shape and status, never by a value.

    Args:
        response: The reply, or ``None`` when none was seen.

    Returns:
        ``none`` for no body, ``text/plain``, ``JSON, keys <names>`` for a JSON object, or
        the content type, then ``, status <n>``.
    """
    if response is None:
        return "none"
    media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if not response.content:
        shape = "none"
    elif media == "text/plain":
        shape = media
    else:
        shape = media or "no content type"
        try:
            body: object = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            shape = f"JSON, keys {', '.join(cast('dict[str, object]', body))}"
    return f"{shape}, status {response.status_code}"


class _RefusalMeans(enum.Enum):
    """What Robinhood's refusal of a step's order, a 4xx other than 408 or 409, means for it."""

    ANSWER = enum.auto()
    """The order wasn't placed, and the refusal answers the step's question."""
    NO_ANSWER = enum.auto()
    """The order wasn't placed, and the step's question stays open."""
    MAYBE_PLACED = enum.auto()
    """The order may have been placed, since what v2's 4xx means is unchecked live: a refusal
    stops the run with the order listed still open, as a 5xx does, and each stop on the send says
    to check the app."""


@dataclass(frozen=True)
class _RawOrder:
    order_id: str | None
    client_order_id: str | None
    state: str | None
    time_in_force: str | None


def _raw_order(answer: object) -> _RawOrder:
    """Read a v2 order answer's id, client order id, state and time in force, ``None`` if lacking.

    Only a JSON object's string values count, and an id only when it is a UUID as
    ``str(uuid.uuid4())`` writes one: the raw POST returns the answer as Robinhood sent it,
    unchecked, and the id goes into the read's and the cancel's paths.
    """
    if not isinstance(answer, Mapping):
        return _RawOrder(None, None, None, None)
    order = cast("Mapping[str, object]", answer)
    config = order.get("limit_order_config")
    time_in_force = (
        cast("Mapping[str, object]", config).get("time_in_force")
        if isinstance(config, Mapping)
        else None
    )
    found = (order.get("id"), order.get("client_order_id"), order.get("state"), time_in_force)
    order_id, client_order_id, state, answered = (
        value if isinstance(value, str) else None for value in found
    )
    try:
        shaped = order_id is not None and str(uuid.UUID(order_id)) == order_id
    except ValueError:
        shaped = False
    return _RawOrder((order_id if shaped else None), client_order_id, state, answered)


def _cookies(client: Client) -> _Cookies:
    jar = cast("httpx2.Client", client._state.http).cookies.jar
    return {(item.domain, item.path, item.name): (item.value, item.expires) for item in jar}


def _changed(before: _Cookies, after: _Cookies) -> list[_CookieKey]:
    """Each cookie in ``after`` that ``before`` didn't hold as it is: set, or set again changed."""
    return [key for key, held in after.items() if before.get(key) != held]


def _reaches_app(domain: str) -> bool:
    bare = domain.lstrip(".")
    return bare == APP_HOST or APP_HOST.endswith(f".{bare}")


def _count_states(orders: Iterable[CryptoApiOrder]) -> str:
    counted = collections.Counter(order.state or "no state" for order in orders)
    known = [state for state in ORDER_STATES if state in counted]
    other = sorted(state for state in counted if state not in ORDER_STATES)
    counts = ", ".join(f"{state} {counted[state]}" for state in (*known, *other)) or "no orders"
    return f"{counts}; outside the five known: {', '.join(other) or 'none'}"


class CryptoTradingApiSection:
    """Runs the official Crypto Trading API rows of the step table on the owner's keys."""

    def __init__(
        self, desk: OrderDesk, *, client: Client, gate: Gate, clock: Clock, pair: str
    ) -> None:
        """Run the official API rows on ``client`` through ``desk``'s safeguards.

        Args:
            desk: The run's order desk.
            client: The run's client, every non-GET request through ``gate``; it loads the
                key file from beside its stored session.
            gate: The approval gate.
            clock: The clock the cancel's read-back waits on.
            pair: The crypto pair's asset code, quoted in USD here.
        """
        self._desk = desk
        self._client = client
        self._gate = gate
        self._clock = clock
        self._symbol = f"{pair}-{QUOTE_CODE}"
        self._unloaded: str | None = NO_KEY_FILE
        """Why the keys aren't loaded; ``None`` once they are."""
        self._resting: CryptoApiOrder | None = None
        self._sent: tuple[Decimal, Decimal] = (Decimal(0), Decimal(0))
        """The resting limit buy's quantity and limit price, as sent."""
        self._client_order_id = str(uuid.uuid4())
        """The resting limit buy's client order id, which the duplicate sends again."""
        self._cookies_before: _Cookies = {}
        self._planned_cookies: list[_CookieKey] = []
        """The cookies set during the planners' official reads, before the limit buy's snapshot."""
        self._named: dict[Step, str] = {}
        """The client order id each step's stops name, for a step whose order may lack another."""

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Give each official API row's runner, which returns the row's outcome.

        Returns:
            The limit buy, the duplicate, the state filter reads, the cancel, each stop, the
            raw v2 limit buy, the cookie check and the order count, by row.
        """
        stops = {
            step: functools.partial(self._stop_loss, time_in_force=time_in_force)
            for step, time_in_force in zip(CRYPTO_API_STOPS, TIMES_IN_FORCE, strict=True)
        }
        return {
            CRYPTO_API_LIMIT_BUY: self._limit_buy,
            CRYPTO_API_DUPLICATE: self._duplicate,
            CRYPTO_API_STATE_FILTER: self._state_filter,
            CRYPTO_API_CANCEL: self._cancel_resting,
            **stops,
            CRYPTO_API_RAW_LIMIT_BUY: self._raw_limit_buy,
            CRYPTO_API_COOKIES: self._cookie_check,
            CRYPTO_API_ORDER_STATES: self._order_states,
        }

    def planners(self) -> dict[Step, Callable[[Step], Plan]]:
        """Each official API order step's planner, for the confirmation screen.

        A planner loads or checks the keys as its step's runner does and calls the pricing half
        it calls, on reads made now, leaving the checks of the run's state (the resting order,
        the buying power) to the step. A cookie its reads set is kept for the cookie check.
        """
        return {
            CRYPTO_API_LIMIT_BUY: self._plan_limit_buy,
            CRYPTO_API_DUPLICATE: self._plan_limit_order,
            **dict.fromkeys(CRYPTO_API_STOPS, self._plan_stop_loss),
            CRYPTO_API_RAW_LIMIT_BUY: self._plan_limit_order,
        }

    def _plan_limit_buy(self, step: Step) -> Plan:
        def figures() -> Figures:
            self._load_keys()
            _, price, most = self._limit_figures()
            return price, most

        return self._planned(step, figures)

    def _plan_limit_order(self, step: Step) -> Plan:
        def figures() -> Figures:
            self._check_keys()
            _, price, most = self._limit_figures()
            return price, most

        return self._planned(step, figures)

    def _plan_stop_loss(self, step: Step) -> Plan:
        def figures() -> Figures:
            self._check_keys()
            _, stop, most = self._stop_figures()
            return stop, most

        return self._planned(step, figures)

    def _planned(self, step: Step, figures: Callable[[], Figures]) -> Plan:
        """Plan ``step`` from ``figures``, keeping each cookie its official reads set.

        The limit buy's snapshot, which the cookie check compares the jar with, comes after the
        plan, so a cookie set only here would otherwise go unnamed.
        """
        before = _cookies(self._client)
        plan = plan_of(step, figures)
        self._planned_cookies += _changed(before, _cookies(self._client))
        return plan

    def _limit_buy(self, step: Step) -> Outcome:
        self._cookies_before = _cookies(self._client)
        self._load_keys()
        smallest, price, most = self._limit_figures()
        self._read_and_mask_account_covering(most)
        placed = self._place(
            step,
            most,
            lambda: self._client.order_crypto_api_limit(
                self._symbol, smallest, "buy", price, client_order_id=self._client_order_id
            ),
            refusal_means=_RefusalMeans.NO_ANSWER,
            ending=CancelledBy(CRYPTO_API_CANCEL.name),
        )
        if not isinstance(placed, CryptoApiOrder):
            return placed
        self._check_open(step, placed)
        self._resting, self._sent = placed, (smallest, price)
        config = placed.limit_order_config
        answered = None if config is None else config.time_in_force
        return Outcome(f"resting, time in force answered: {answered or 'none'}")

    def _duplicate(self, step: Step) -> Outcome:
        first = self._first()
        smallest, price = self._sent
        # It resends the first order's body, so that price is checked against the market and
        # the buying power read now.
        _, quote, _ = self._market()
        refusal = far_enough(PriceSide.BELOW, price, quote)
        if refusal is not None:
            self._desk.skip(refusal)
        most = most_limit(price, smallest)
        self._read_and_mask_account_covering(most)
        placed = self._place(
            step,
            most,
            lambda: self._client.order_crypto_api_limit(
                self._symbol, smallest, "buy", price, client_order_id=self._client_order_id
            ),
            refusal_means=_RefusalMeans.ANSWER,
        )
        if not isinstance(placed, CryptoApiOrder):
            return placed
        if placed.id == first.id:
            self._desk.ledger.still_open.remove(step.name)
            return Outcome("accepted, answered with the first order")
        self._check_open(step, placed)
        return Outcome(f"accepted as a second order; {self._cancelled(step, self._id(placed))}")

    def _state_filter(self, step: Step) -> Outcome:
        first = self._first()
        parts = [f"{state}: {self._lists(first, state)}" for state in FILTERED_STATES]
        listed = attempt(self._client.get_all_crypto_api_orders, failed)
        if isinstance(listed, str):
            same_id = listed
        else:
            same_id = str(sum(order.client_order_id == self._client_order_id for order in listed))
        return Outcome("; ".join([*parts, f"orders with its client order id: {same_id}"]))

    def _lists(self, first: CryptoApiOrder, state: str) -> str:
        found = attempt(
            lambda: self._client.get_all_crypto_api_orders(
                state=cast(
                    'Literal["open", "canceled", "partially_filled", "filled", "failed"]', state
                )
            ),
            failed,
        )
        if isinstance(found, str):
            return found
        return "lists it" if any(order.id == first.id for order in found) else "doesn't list it"

    def _cancel_resting(self, step: Step) -> Outcome:
        first = self._first()
        outcome = self._cancelled(step, self._id(first), opened=CRYPTO_API_LIMIT_BUY)
        self._resting = None
        return Outcome(outcome)

    def _stop_loss(self, step: Step, time_in_force: str) -> Outcome:
        self._check_keys()
        smallest, stop, at_stop = self._stop_figures()
        # Triggered, a stop-loss buy is a market buy: no price caps it, so the screen shows no
        # most, and the buying power is checked at the stop.
        self._read_and_mask_account_covering(at_stop)
        placed = self._place(
            step,
            None,
            lambda: self._client.order_crypto_api_stop_loss(
                self._symbol, smallest, "buy", stop, time_in_force=time_in_force
            ),
            refusal_means=_RefusalMeans.ANSWER,
        )
        if not isinstance(placed, CryptoApiOrder):
            return placed
        self._check_open(step, placed)
        config = placed.stop_loss_order_config
        answered = None if config is None else config.time_in_force
        shape = self._cancel(step, self._id(placed))
        return Outcome(
            f"rested, cancel confirmed, reply {shape}; time in force answered: {answered or 'none'}"
        )

    def _raw_limit_buy(self, step: Step) -> Outcome:
        self._check_keys()
        smallest, price, most = self._limit_figures()
        number = self._read_and_mask_account_covering(most).account_number
        if not number:
            self._desk.skip(NO_API_ACCOUNT_NUMBER)
        client_order_id = str(uuid.uuid4())
        self._named[step] = client_order_id
        body = {
            "symbol": self._symbol,
            "client_order_id": client_order_id,
            "side": "buy",
            "type": "limit",
            "limit_order_config": {
                "asset_quantity": f"{smallest:f}",
                "limit_price": f"{price:f}",
                "time_in_force": RAW_TIME_IN_FORCE,
            },
        }
        path = f"{V2_ORDERS_PATH}?{urlencode({'account_number': number})}"
        answer = self._place(
            step,
            most,
            lambda: self._client.post_crypto_api_raw(path, json=body),
            refusal_means=_RefusalMeans.MAYBE_PLACED,
        )
        if isinstance(answer, Outcome):
            return answer
        order = _raw_order(answer)
        order_id = order.order_id
        if order_id is None:
            self._stop(step, f"{MAY_HAVE_BEEN_PLACED}, {NO_ORDER_ID}")
        # An id answered for another order would cancel that one instead.
        if order.client_order_id != client_order_id:
            self._stop(step, f"{MAY_HAVE_BEEN_PLACED}, {OTHER_CLIENT_ORDER_ID}")
        seen = self._read_or_stop_before_cancel(step, order_id, order.state)
        shape = self._cancel_and_read_back(
            step,
            order_id,
            lambda: self._client.post_crypto_api_raw(f"{V2_ORDERS_PATH}{order_id}/cancel/"),
        )
        placed = "; ".join(seen) or "rested"
        return Outcome(
            f"{placed}, cancel confirmed, reply {shape}; "
            f"time in force answered: {order.time_in_force or 'none'}"
        )

    def _read_or_stop_before_cancel(
        self, step: Step, order_id: str, state: str | None
    ) -> list[str]:
        """Read the raw order ``step`` placed before its cancel; return each state seen not open.

        ``state`` is the one v2 answered. Unlike a v1 step's order, this one is cancelled unless
        the read finds it ended or filled: v2's first state and the v1 read of a v2 order are
        unproven live, and a stop before the cancel would leave it resting. An order read ended or
        filled stops the run at ``step`` uncancelled, listed as ``_stop_on_state`` lists it.
        """
        seen: list[str] = []
        if state != _OPEN:
            seen.append(f"{state or 'no state'} when placed")
        before = attempt(
            lambda: self._client.get_crypto_api_order_info(order_id),
            lambda exc: f"not read before its cancel, {error_kind(exc)}",
        )
        if isinstance(before, str):
            seen.append(before)
        else:
            found = before.state or "no state"
            if found in _ENDED:
                self._stop_on_state(step, before, "; ".join([*seen, f"{found} before its cancel"]))
            if found != _OPEN:
                seen.append(f"{found} before its cancel")
        return seen

    def _cookie_check(self, step: Step) -> Outcome:
        self._check_keys()
        since = _changed(self._cookies_before, _cookies(self._client))
        found = list(dict.fromkeys([*self._planned_cookies, *since]))
        if not found:
            return Outcome("none set")
        named = ", ".join(f"{domain} {name}" for domain, _, name in found)
        reaches = "yes" if any(_reaches_app(domain) for domain, _, _ in found) else "no"
        return Outcome(f"set: {named}; reaches {APP_HOST}: {reaches}")

    def _order_states(self, step: Step) -> Outcome:
        self._check_keys()
        orders = attempt(self._client.get_all_crypto_api_orders, failed)
        return Outcome(orders if isinstance(orders, str) else _count_states(orders))

    def _load_keys(self) -> None:

        def unloaded(exc: Exception) -> str:
            # Named by its kind alone: the message names the file.
            return f"{KEY_FILE_NOT_LOADED}, {error_kind(exc)}"

        loaded = attempt(lambda: loads_owner_keys(self._client), unloaded)
        if isinstance(loaded, str):
            self._unloaded = loaded
        else:
            self._unloaded = None if loaded else NO_KEY_FILE
        self._check_keys()

    def _check_keys(self) -> None:
        if self._unloaded is not None:
            self._desk.skip(self._unloaded)

    def _first(self) -> CryptoApiOrder:
        self._check_keys()
        if self._resting is None:
            self._desk.skip(NO_ORDER_RESTING)
        return self._resting

    def _market(self) -> tuple[Decimal, Quote, Decimal]:
        """The pair's smallest order, its quote and its price increment; skips without them."""
        pairs = self._desk.skip_unless_read(
            lambda: self._client.get_crypto_api_trading_pairs_by_symbols(self._symbol),
            "crypto API pair",
        )
        pair = pairs[0] if pairs else None
        if not isinstance(pair, CryptoApiTradingPair):
            self._desk.skip(NO_QUOTE)
        smallest, increment = pair.min_order_size, pair.quote_increment
        if smallest is None or increment is None or min(smallest, increment) <= 0:
            self._desk.skip(NO_QUOTE)
        quotes = self._desk.skip_unless_read(
            lambda: self._client.get_crypto_api_best_bid_ask(self._symbol), "crypto API quote"
        )
        found = quotes[0] if quotes else None
        if not isinstance(found, CryptoApiBidAsk):
            self._desk.skip(NO_QUOTE)
        quote = Quote(found.bid_inclusive_of_sell_spread, found.ask_inclusive_of_buy_spread)
        return smallest, quote, increment

    def _limit_figures(self) -> tuple[Decimal, Decimal, Decimal]:
        """A limit buy's pricing half: the pair's smallest order, its price far below the quote
        read now, and its cost, the smallest order at that price.

        Skipped without the pair or a quote, or when the price is near the market.
        """
        smallest, quote, increment = self._market()
        price = self._far(PriceSide.BELOW, quote, increment)
        most = most_limit(price, smallest)
        return smallest, price, most

    def _stop_figures(self) -> tuple[Decimal, Decimal, Decimal]:
        """A stop-loss buy's pricing half: the pair's smallest order, its stop far above the
        quote read now, and the smallest order's cost at the stop, which the buying power must
        cover.

        Skipped without the pair or a quote, or when the stop is near the market.
        """
        smallest, quote, increment = self._market()
        stop = self._far(PriceSide.ABOVE, quote, increment)
        return smallest, stop, most_limit(stop, smallest)

    def _far(self, side: PriceSide, quote: Quote, increment: Decimal) -> Decimal:
        price = step_price(side, quote, increment)
        if isinstance(price, str):
            self._desk.skip(price)
        refusal = far_enough(side, price, quote)
        if refusal is not None:
            self._desk.skip(refusal)
        return price

    def _read_and_mask_account_covering(self, most: Decimal) -> CryptoApiAccount:
        """Read and mask the official API account; skip unless its buying power covers ``most``.

        Once read, the account's number shows as ``{API}`` on every later screen and reason line,
        as written and as the raw step's query encodes it.
        """
        account = self._desk.skip_unless_read(
            self._client.get_crypto_api_account, "crypto API account"
        )
        if account.account_number:
            # Masked first, since the encoded form can hold the number itself: "1%2" is "1%252".
            self._desk.mask_also(quote_plus(account.account_number), API_ACCOUNT_LABEL)
            self._desk.mask_also(account.account_number, API_ACCOUNT_LABEL)
        if not covers(most, account.buying_power):
            self._desk.skip(BUYING_POWER_SHORT)
        return account

    def _place(
        self,
        step: Step,
        most: Decimal | None,
        call: Callable[[], _T],
        *,
        refusal_means: _RefusalMeans,
        ending: Ending | CancelledBy = Ending.AT_ONCE,
    ) -> _T | Outcome:
        """Send one order on approval: the call's answer, or the outcome of one that didn't rest.

        ``ending`` is how its screen says the order ends: cancelled at once, or left resting
        until the step it names cancels it.
        ``refusal_means`` says what Robinhood's refusal of the order means for the step.
        """
        self._desk.check_terminal(step)
        screen = Screen(
            step.name,
            self._desk.gate_account,
            most,
            ending,
        )
        sent = send_once(
            self._gate,
            screen,
            call,
            on_approve=lambda: self._desk.ledger.still_open.add(step.name),
            restamp=self._restamp,
            on_interrupt=lambda window: self._desk.note_interrupted(step, window),
        )
        if not isinstance(sent, NotSent):
            return sent
        exc = sent.error
        if exc is None:
            return DECLINED
        # The pair read and the library's checks come before the screen: only an approved
        # request can have gone out.
        if not window_approved(sent.window):
            return skipped(f"{ORDER_NOT_SENT}, {error_kind(exc)}")
        maybe_placed = refusal_means is _RefusalMeans.MAYBE_PLACED
        if sent.may_have_been_taken or (maybe_placed and is_refusal(exc)):
            self._desk.write_rejection(step, exc)
            cause = f"{MAY_HAVE_BEEN_PLACED}, {error_kind(exc)}"
            self._stop(step, f"{cause}; {CHECK_THE_APP}" if maybe_placed else cause)
        self._desk.ledger.still_open.remove(step.name)
        if is_refusal(exc):
            answered = refusal_means is _RefusalMeans.ANSWER and refuses_the_request(exc)
            self._desk.refused(exc, answered=answered)
        return skipped(f"{ORDER_NOT_SENT}, {error_kind(exc)}")

    def _restamp(self, request: httpx2.Request) -> None:
        restamp_signed(request, self._client)

    def _check_open(self, step: Step, order: CryptoApiOrder) -> None:
        state = order.state or "no state"
        if state != _OPEN:
            self._stop_on_state(step, order, f"{state} when placed")

    def _stop_on_state(
        self, step: Step, order: CryptoApiOrder, cause: str, *, opened: Step | None = None
    ) -> NoReturn:
        """Stop the run at ``step``; ``order``, the one ``opened`` (``step`` unless given) placed,
        is a round trip unfinished once it bought any, and off the still-open list once it ended."""
        opened = step if opened is None else opened
        state = order.state
        # An order cancelled or failed may have filled in part first: what filled was bought.
        filled = order.filled_asset_quantity
        if state in _BOUGHT or (filled is not None and filled > 0):
            self._desk.ledger.unfinished.add(opened.name)
        if state in _ENDED:
            self._desk.ledger.still_open.remove(opened.name)
        self._stop(step, cause)

    def _stop(self, step: Step, cause: str) -> NoReturn:
        """Stop the run at ``step`` for ``cause``, naming the client order id it registered."""
        named = self._named.get(step)
        self._desk.stop(step, cause if named is None else f"{cause}, client order id {named}")

    def _id(self, order: CryptoApiOrder) -> str:
        # The library refuses an answer without an id, so a placed order has one.
        return cast("str", order.id)

    def _cancelled(self, step: Step, order_id: str, *, opened: Step | None = None) -> str:
        shape = self._cancel(step, order_id, opened=opened)
        return f"cancelled, reply {shape}; read back {_CANCELLED}"

    def _cancel(self, step: Step, order_id: str, *, opened: Step | None = None) -> str:
        """Cancel the order ``opened`` (``step`` unless given) placed once a read finds it open;
        name the cancel's reply.

        An order found in another state, or a failed read, stops the run at ``step``: ``opened``
        stays listed open, or as a round trip unfinished once it bought, and off the list once it
        ended.
        """
        before = self._read(step, order_id)
        state = before.state or "no state"
        if state != _OPEN:
            self._stop_on_state(step, before, f"{state} before its cancel", opened=opened)
        return self._cancel_and_read_back(
            step, order_id, lambda: self._client.cancel_crypto_api_order(order_id), opened=opened
        )

    def _cancel_and_read_back(
        self, step: Step, order_id: str, send: Callable[[], object], *, opened: Step | None = None
    ) -> str:
        """Cancel the order ``opened`` (``step`` unless given) placed through ``send``, and wait
        for it to read back cancelled.

        A failure stops the run at ``step``, ``opened`` still listed open, or as a round trip
        unfinished once it bought.

        Returns:
            The cancel's reply, named by :func:`reply_shape`.
        """
        opened = step if opened is None else opened
        replies: list[httpx2.Response] = []

        def cancel() -> None:
            with self._gate.cancelling(order_id), self._replies(replies):
                send()

        attempt(cancel, lambda exc: self._stop(step, f"cancel {error_kind(exc)}"))
        shape = reply_shape(replies[-1] if replies else None)
        deadline = self._clock.now() + _CANCEL_WAIT_SECONDS
        order = self._read(step, order_id)
        while order.state == _OPEN:
            if self._clock.now() >= deadline:
                self._stop(step, f"{_OPEN} when its wait ended")
            self._clock.sleep(POLL_SECONDS)
            order = self._read(step, order_id)
        state = order.state or "no state"
        if state != _CANCELLED:
            self._stop_on_state(step, order, f"{state} after its cancel", opened=opened)
        filled = order.filled_asset_quantity
        if filled is not None and filled > 0:
            self._stop_on_state(step, order, f"{_CANCELLED} after a partial fill", opened=opened)
        self._desk.ledger.still_open.remove(opened.name)
        return shape

    def _read(self, step: Step, order_id: str) -> CryptoApiOrder:
        return attempt(
            lambda: self._client.get_crypto_api_order_info(order_id),
            lambda exc: self._stop(step, error_kind(exc)),
        )

    @contextmanager
    def _replies(self, replies: list[httpx2.Response]) -> Generator[None, None, None]:
        """Add to ``replies`` each reply the client receives while the block runs."""
        http = cast("httpx2.Client", self._client._state.http)
        saved = http.event_hooks
        http.event_hooks = {**saved, "response": [*saved["response"], replies.append]}
        try:
            yield
        finally:
            http.event_hooks = saved
