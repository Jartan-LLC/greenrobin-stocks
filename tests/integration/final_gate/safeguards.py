"""The final-gate tool's safeguards: pure checks on prices, costs, cash, sessions and holdings.

Nothing here reads the network. The run reads the quote, account, day trades, market hours,
positions and lots, and these functions decide from what it read: how far a price must be
from the market, the far price itself on the instrument's increment, the most a single-leg
buy can cost and whether settled cash covers it, how many stock round trips the day-trade
count allows, whether a step's session is open, which held positions a sell may use and which
of them it keeps, which lot the tax-lot sell may use, and what kind of state an order is in.
A spread's prices and costs are ``spread_prices.py``'s, whether a failed request changed
nothing is ``refusals.py``'s, and the exact arithmetic is ``exact.py``'s.

A stock price and a stock market buy's collar go through the library's ``shape_price``, and a
crypto market buy's price and by-dollar quantity through the library's ``collared_price`` and
``by_dollar_quantity``. Option, crypto limit and product prices are floored or ceiled on their
increment by ``exact.on_step``, an option's increment being the tick the library's
``band_tick`` picks. A function that can refuse returns the price or the refusal's words,
:data:`NO_QUOTE` or :data:`TOO_NEAR`. An option order's state word is read against
:data:`RESTING_WORD` and :data:`WAITING_WORDS`.
"""

import datetime
import enum
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import (
    Decimal,
    localcontext,
)
from typing import Final

from greenrobin_stocks import (
    Account,
    DayTradeHistory,
    MarketHours,
    OptionTickSchedule,
    StockInstrument,
    StockPosition,
    TaxLot,
    TaxLotToSell,
    UnknownSymbol,
)
from greenrobin_stocks._crypto.placement import collared_price
from greenrobin_stocks._option_orders._placement.ticks import band_tick
from greenrobin_stocks._orders.increments import by_dollar_quantity
from greenrobin_stocks._stock_orders._placement.increments import QUANTITY_PLACES, shape_price
from tests.integration.final_gate.exact import exact_context, on_step, product

NO_QUOTE: Final = "no quote"
TOO_NEAR: Final = "too near the market"
TRAIL_PERCENT: Final = Decimal(50)
"""The trailing stop's trail, in percent."""

STOCK_QUANTITY_STEP: Final = Decimal(1).scaleb(-QUANTITY_PLACES)
"""The one quantity step a stock by-dollar buy may exceed its amount by."""

OPTION_MULTIPLIER: Final = Decimal(100)
"""The shares per contract a cap is set for, and the multiplier counted when an option's record
gives none."""

STOP_TICKS: Final = 5
"""The fewest ticks an option buy stop sits above the ask, however small the ask."""

RESTING_WORD: Final = "confirmed"
"""The option order state word that counts as Robinhood having taken the order: the resting
state of the one recorded order progression on this login. Never a word of
:data:`WAITING_WORDS`."""

WAITING_WORDS: Final = frozenset({"unconfirmed", "queued"})
"""The option order state words an XSP or spread step waits out before it reads the order."""

TRADABLE: Final = "tradable"
"""The ``tradability`` of an instrument Robinhood takes an order on. A stock sell takes no other:
Robinhood refuses a sell of any other, which stops the run."""

_HALF: Final = Decimal("0.5")
_ONE_AND_A_HALF: Final = Decimal("1.5")
_MARGIN_DAY_TRADE_LIMIT: Final = 3
_STOCK_ROUND_TRIPS: Final = 2


@dataclass(frozen=True)
class Quote:
    """The market an order's distance is measured from, read just before the order.

    Attributes:
        bid: The bid, or ``None`` when the quote read gives none.
        ask: The ask, or ``None`` when the quote read gives none.
    """

    bid: Decimal | None
    ask: Decimal | None


class PriceSide(enum.Enum):
    """Which side of the market an order's price must be on to stay far from it."""

    BELOW = "below"
    """A buy limit or a sell stop: at most half the bid."""
    ABOVE = "above"
    """A sell limit or a buy stop: at least one and a half times the ask."""


class Session(enum.Enum):
    """The market session a step's order needs to rest or fill."""

    REGULAR = "regular"
    EXTENDED = "extended"
    NONE = "none"


class OrderState(enum.Enum):
    """What an order's re-read says it is, as far as the safeguards care."""

    OPEN = "open"
    FILLED = "filled"
    PARTLY_FILLED = "partly filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    FAILED = "failed"


FILLED_STATES: Final = frozenset({OrderState.FILLED, OrderState.PARTLY_FILLED})
"""The order states a resting order's step stops on: a fill is a position to unwind."""


def far_bound(side: PriceSide, quote: Quote) -> Decimal | str:
    """Give the far-price rule's bound: the price an order on ``side`` may reach and no further.

    The rule's one statement, which :func:`far_enough` checks a price against and the price
    functions start from.

    Args:
        side: The side of the market the price must be on.
        quote: The quote read just before the order.

    Returns:
        Half the bid (``BELOW``) or one and a half times the ask (``ABOVE``), exactly;
        :data:`NO_QUOTE` when the bid or ask that side needs is absent.
    """
    if side is PriceSide.BELOW:
        return NO_QUOTE if quote.bid is None else product(quote.bid, _HALF)
    return NO_QUOTE if quote.ask is None else product(quote.ask, _ONE_AND_A_HALF)


def far_enough(side: PriceSide, price: Decimal, quote: Quote) -> str | None:
    """Check that a price is far enough from the market to neither fill nor trigger.

    Args:
        side: The side of the market the price must be on.
        price: The price the order sends; for a stop-limit, its stop price.
        quote: The quote read just before the order.

    Returns:
        ``None`` when the price is at or below :func:`far_bound` (``BELOW``) or at or above
        it (``ABOVE``), the bound itself passing; :data:`NO_QUOTE` when the bound has no
        quote to start from; :data:`TOO_NEAR` otherwise.
    """
    bound = far_bound(side, quote)
    if isinstance(bound, str):
        return bound
    far = price <= bound if side is PriceSide.BELOW else price >= bound
    return None if far else TOO_NEAR


def stock_price(side: PriceSide, quote: Quote, tick: Decimal | None) -> Decimal | str:
    """Choose a stock order's far price, on the increment the library accepts.

    Args:
        side: The side of the market the price must be on.
        quote: The stock's quote.
        tick: The instrument's ``min_tick_size``, or ``None``.

    Returns:
        :func:`far_bound` shaped down (``BELOW``) or up (``ABOVE``) by the library's
        ``shape_price``; :data:`NO_QUOTE` when the bound has none; :data:`TOO_NEAR` when the
        shaped price is zero.
    """
    bound = far_bound(side, quote)
    if isinstance(bound, str):
        return bound
    direction = "down" if side is PriceSide.BELOW else "up"
    return shape_price(bound, direction, tick=tick) or TOO_NEAR


def option_price(side: PriceSide, quote: Quote, ticks: OptionTickSchedule | None) -> Decimal | str:
    """Choose an option order's far price, on the option's tick.

    Args:
        side: ``BELOW`` for a buy limit, ``ABOVE`` for a buy stop.
        quote: The option's market data, read as a quote.
        ticks: The option's ``min_ticks``, or ``None``.

    Returns:
        ``BELOW``: :func:`far_bound`, floored. ``ABOVE``: the greater of :func:`far_bound`
        and the ask plus :data:`STOP_TICKS` of its tick, ceiled; the second keeps a stop on a
        contract of a few cents several ticks away. Either is on the tick ``band_tick`` gives
        at the price itself, the tick the library checks it against. :data:`NO_QUOTE` when
        the bound has none or no tick is found for it; :data:`TOO_NEAR` when the floored
        price is zero.
    """
    far = far_bound(side, quote)
    if isinstance(far, str):
        return far
    up = side is PriceSide.ABOVE
    if up:
        at_ask = None if quote.ask is None else band_tick(quote.ask, ticks)
        if quote.ask is None or at_ask is None:
            return NO_QUOTE
        with localcontext(exact_context()):
            far = max(far, quote.ask + STOP_TICKS * at_ask[0])
    chosen = band_tick(far, ticks)
    if chosen is None:
        return NO_QUOTE
    price = on_step(far, chosen[0], up=up)
    if up:
        landed = band_tick(price, ticks)
        if landed is None:
            return NO_QUOTE
        price = on_step(price, landed[0], up=True)
    return price or TOO_NEAR


def with_trailing_zeros(price: Decimal) -> str:
    """Write a price with two zero places more than it has, as a ``str`` order argument.

    Args:
        price: A price on its band, as :func:`stock_price` gives it.

    Returns:
        The price in fixed-point notation, a point added if it has none, then ``00``:
        ``0.213400`` for ``0.2134``. It reads back as an equal ``Decimal``.
    """
    written = f"{price:f}"
    return f"{written}{'' if '.' in written else '.'}00"


def step_price(side: PriceSide, quote: Quote, step: Decimal) -> Decimal | str:
    """Choose a far price on a given increment, for a crypto pair or a product.

    Args:
        side: The side of the market the price must be on.
        quote: The instrument's quote.
        step: The price increment, greater than zero.

    Returns:
        :func:`far_bound` floored to ``step`` (``BELOW``) or ceiled to it (``ABOVE``);
        :data:`NO_QUOTE` when the bound has none; :data:`TOO_NEAR` when the price is zero.
    """
    bound = far_bound(side, quote)
    if isinstance(bound, str):
        return bound
    return on_step(bound, step, up=side is PriceSide.ABOVE) or TOO_NEAR


def most_limit(price: Decimal, quantity: Decimal) -> Decimal:
    """Give the most a limit buy can cost: ``price`` times ``quantity``."""
    return product(price, quantity)


def most_option(price: Decimal, quantity: Decimal, multiplier: Decimal | None) -> Decimal:
    """Give the most an option limit buy can cost.

    Args:
        price: The limit price per share.
        quantity: The number of contracts.
        multiplier: The contract's multiplier as Robinhood reports it, or ``None``, which
            counts as 100.

    Returns:
        ``price`` times ``quantity`` times the multiplier: 35 for 0.35 on one contract.
    """
    shares = OPTION_MULTIPLIER if multiplier is None else multiplier
    return product(product(price, quantity), shares)


def most_market_buy(ask: Decimal, quantity: Decimal, tick: Decimal | None) -> Decimal:
    """Give the most a stock market buy can cost: its collar times its quantity.

    Args:
        ask: The ask the library builds the collar from.
        quantity: The quantity.
        tick: The instrument's ``min_tick_size``, or ``None``.

    Returns:
        The ask shaped up by the library's ``shape_price``, as the library builds the
        collar, times ``quantity``.
    """
    return product(shape_price(ask, "up", tick=tick), quantity)


def most_by_dollar(amount: Decimal, step: Decimal, ask: Decimal) -> Decimal:
    """Give the most a by-dollar buy can cost: the amount and one quantity step at the ask.

    Args:
        amount: The dollar amount asked.
        step: The quantity step the buy may exceed the amount by, :data:`STOCK_QUANTITY_STEP`.
        ask: The ask.

    Returns:
        ``amount`` plus ``step`` times ``ask``.
    """
    with localcontext(exact_context()):
        return amount + step * ask


def most_crypto_by_dollar(
    amount: Decimal, step: Decimal, ask: Decimal, increment: Decimal
) -> Decimal:
    """Give the most a crypto market buy by dollar amount can cost at a given ask.

    Robinhood fills the buy at no more than the price it is sent with, the ask with Robinhood's
    1% collar, so the price the library builds at ``ask`` times the quantity it builds there is
    the most the buy can cost at that ask: up to about 1% over the amount and one quantity step.
    The library reads the quote again when it places the order and builds the body from that
    read, so the body's price times its quantity can differ from this figure by the quote's move
    between the two reads.

    Args:
        amount: The dollar amount asked.
        step: The pair's quantity step.
        ask: The ask the gate read.
        increment: The pair's price increment.

    Returns:
        The library's ``collared_price`` for ``ask`` times its ``by_dollar_quantity`` for
        ``amount`` at ``ask``.
    """
    return product(collared_price("buy", ask, increment), by_dollar_quantity(amount, ask, step))


def settled_cash(account: Account) -> Decimal | None:
    """Read an account's settled cash: its cash less its funds not yet settled.

    Args:
        account: The gate account, read just before the buy.

    Returns:
        ``cash`` minus ``unsettled_funds``, or ``None`` when either is ``None``.
    """
    if account.cash is None or account.unsettled_funds is None:
        return None
    with localcontext(exact_context()):
        return account.cash - account.unsettled_funds


def covers(most: Decimal, settled: Decimal | None) -> bool:
    """Tell whether settled cash covers the most a buy can cost.

    Args:
        most: The most the buy can cost.
        settled: The settled cash, or ``None`` when the read doesn't report it.

    Returns:
        ``True`` when ``settled`` is known and at least ``most``.
    """
    return settled is not None and most <= settled


def day_trade_count(history: DayTradeHistory) -> int | None:
    """Count an account's recent day trades, stock and option together.

    Args:
        history: The gate account's day-trade read.

    Returns:
        The number of equity and option day trades, or ``None`` when either list is
        ``None``, which the run treats as a failed read.
    """
    if history.equity_day_trades is None or history.option_day_trades is None:
        return None
    return len(history.equity_day_trades) + len(history.option_day_trades)


def stock_round_trips_allowed(account_type: str, count: int) -> int:
    """Give how many of the stock round trips may run without a fourth day trade.

    Each stock round trip is one day trade. The four-day-trade rule binds margin accounts
    only; every type other than ``cash`` takes the margin rule.

    Args:
        account_type: The gate account's type.
        count: The recent day-trade count.

    Returns:
        Both round trips for a cash account; for a margin account, as many of them as keep
        the count, their day trades added, below the four-day-trade limit.
    """
    if account_type == "cash":
        return _STOCK_ROUND_TRIPS
    return max(0, min(_STOCK_ROUND_TRIPS, _MARGIN_DAY_TRADE_LIMIT - count))


def session_open(hours: MarketHours | None, session: Session, now: float) -> bool:
    """Tell whether a step's session is open.

    Args:
        hours: The market's hours today, or ``None`` when the read gave none.
        session: The session the step needs.
        now: The clock's time, in seconds since the epoch.

    Returns:
        ``True`` for :attr:`Session.NONE`; else ``True`` only when the market opens today
        and ``now`` is at or after the session's opening and before its closing (the
        extended session runs from ``extended_opens_at`` to ``extended_closes_at``). A
        missing bound, or no hours, is closed.
    """
    if session is Session.NONE:
        return True
    if hours is None or hours.is_open is not True:
        return False
    if session is Session.REGULAR:
        opens, closes = hours.opens_at, hours.closes_at
    else:
        opens, closes = hours.extended_opens_at, hours.extended_closes_at
    if opens is None or closes is None:
        return False
    return opens <= datetime.datetime.fromtimestamp(now, datetime.UTC) < closes


@dataclass(frozen=True)
class FittingPosition:
    """A held position a sell may sell one whole share of.

    Attributes:
        symbol: Its symbol.
        available: Its shares available for sells, at least one.
    """

    symbol: str
    available: Decimal


def fitting_positions(positions: Iterable[StockPosition]) -> Iterator[FittingPosition]:
    """Give the held positions a sell may sell one whole share of, in the read's order.

    Args:
        positions: The gate account's stock positions, in the read's order.

    Yields:
        Each with a symbol, at least one share available for sells, and
        ``instrument_is_halted`` not ``True``.
    """
    for held in positions:
        available = held.shares_available_for_sells
        if (
            held.symbol
            and available is not None
            and available >= 1
            and held.instrument_is_halted is not True
        ):
            yield FittingPosition(held.symbol, available)


def tradable_stock(found: StockInstrument | UnknownSymbol | None) -> StockInstrument | None:
    """Give the instrument of a symbol whose shares Robinhood takes a sell of.

    Args:
        found: The symbol's instrument lookup: the instrument, ``UnknownSymbol``, or ``None``
            for no result.

    Returns:
        ``found`` when it is a ``StockInstrument`` whose ``tradability`` is ``tradable``;
        ``None`` otherwise.
    """
    if isinstance(found, StockInstrument) and found.tradability == TRADABLE:
        return found
    return None


def fitting_lot(lots: Iterable[TaxLot], available: Decimal) -> TaxLotToSell | None:
    """Choose the open lot the tax-lot sell may sell whole.

    The sell is a limit order of all of the lot's quantity available, and the library refuses
    a limit order of a fractional lot before sending it.

    Args:
        lots: The position's tax lots, in the read's order.
        available: The position's shares available for sells.

    Returns:
        The sell's entry for the first lot that is selectable, has an id, and has a quantity
        available that is a whole number of shares (``1.00000000`` counts as whole), above
        zero and no more than ``available``: its id and all of that quantity. ``None`` when
        no lot does.
    """
    for candidate in lots:
        lot_id, quantity = candidate.open_lot_id, candidate.quantity_available
        if (
            candidate.is_selectable is True
            and lot_id
            and quantity is not None
            and quantity == quantity.to_integral_value()
            and 0 < quantity <= available
        ):
            return {"open_lot_id": lot_id, "quantity": quantity}
    return None


def order_state(state: str | None, filled_quantity: Decimal | None) -> OrderState:
    """Classify an order's re-read.

    Args:
        state: The order's ``state`` as Robinhood sent it.
        filled_quantity: The quantity filled so far, or ``None``.

    Returns:
        :attr:`OrderState.FILLED` for ``filled``; :attr:`OrderState.PARTLY_FILLED` for any
        other state with a filled quantity above zero, a cancelled one included;
        :attr:`OrderState.CANCELLED` for ``cancelled`` or ``canceled``;
        :attr:`OrderState.REJECTED` for ``rejected``; :attr:`OrderState.FAILED` for
        ``failed``; :attr:`OrderState.OPEN` for anything else, ``None`` included.
    """
    if state == "filled":
        return OrderState.FILLED
    if filled_quantity is not None and filled_quantity > 0:
        return OrderState.PARTLY_FILLED
    if state in {"cancelled", "canceled"}:
        return OrderState.CANCELLED
    if state == "rejected":
        return OrderState.REJECTED
    if state == "failed":
        return OrderState.FAILED
    return OrderState.OPEN


def required_id(value: str | None) -> str:
    """Give an order id the run has already checked is present.

    Raises:
        RuntimeError: The id is missing after all, a fault in the tool, not Robinhood's answer.
    """
    if not value:
        msg = "an order id the run checked is missing"
        raise RuntimeError(msg)
    return value
