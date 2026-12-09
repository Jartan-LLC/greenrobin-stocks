"""The final-gate tool's safeguards: pure checks on prices, costs, cash, sessions and holdings.

Nothing here reads the network. The run reads the quote, account, day trades, market hours,
positions and lots, and these functions decide from what it read: how far a price must be
from the market, the far price itself on the instrument's increment, the most a buy can cost
and whether settled cash covers it, how many stock round trips the day-trade count allows,
whether a step's session is open, which held positions a sell may use and which of them it
keeps, which lot the tax-lot sell may use, what kind of state an order is in, and whether a
failed request is known to have changed nothing.

A stock price and a stock market buy's collar go through the library's ``shape_price``.
Option, spread, crypto and product prices are floored or ceiled on their increment by
``_on_step``, an option's increment being the tick the library's ``band_tick`` picks and a
spread's net price a whole cent. A spread pick checks its price again on the spread's market
with each leg's quote moved against it (:func:`adverse_spread_quote`), so the price still
holds when the step reads the quotes again. The spread at :data:`SCHEDULE_PRICE` sends that
price, not one from its quote, once the quote puts it far enough below the market. A function
that can refuse returns the price or the refusal's words, :data:`NO_QUOTE`, :data:`TOO_NEAR`,
:data:`OFF_TICK_NONE`, :data:`ON_TICK_NONE` or :data:`SCHEDULE_NONE`. An option order's state
word is read against :data:`RESTING_WORD` and :data:`WAITING_WORDS`, and its price against the
one sent (:func:`price_kept`).
Every product, floor and ceiling is exact: it runs in a decimal context that raises rather
than round.
"""

import datetime
import enum
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_CEILING,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    localcontext,
)
from http import HTTPStatus
from typing import Final

from greenrobin_stocks import (
    Account,
    DayTradeHistory,
    MarketHours,
    OptionInstrument,
    OptionTickSchedule,
    RequestFailedError,
    RequestRefusedError,
    StockInstrument,
    StockPosition,
    TaxLot,
    UnknownSymbol,
)
from greenrobin_stocks._option_orders._placement.ticks import band_tick
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._stock_orders._placement.increments import QUANTITY_PLACES, shape_price

NO_QUOTE: Final = "no quote"
TOO_NEAR: Final = "too near the market"
OFF_TICK_NONE: Final = "no whole-cent price off and above the legs' and the multi-leg tick"
ON_TICK_NONE: Final = "no price on every tick below the off-tick one"
SCHEDULE_NONE: Final = "3.05 isn't on the multi-leg tick and off each leg's tick"
NO_TICK: Final = "no tick at the net price to count a re-price by"
"""Why a spread is skipped when a schedule gives no tick at its net price, so the most it may
cost after a re-price isn't known."""
TRAIL_PERCENT: Final = Decimal(50)
"""The trailing stop's trail, in percent."""

STOCK_QUANTITY_STEP: Final = Decimal(1).scaleb(-QUANTITY_PLACES)
"""The one quantity step a stock by-dollar buy may exceed its amount by."""

SPREAD_TICK: Final = Decimal("0.01")
"""A spread's net price increment: the library takes any whole number of cents."""

SCHEDULE_PRICE: Final = Decimal("3.05")
"""The net price of the spread that tells the tick schedules apart: on SPX at $3.00 and above,
on the chain's five-cent multi-leg tick and off its legs' ten-cent tick."""

OPTION_MULTIPLIER: Final = Decimal(100)
"""The shares per contract a cap is set for, and the multiplier counted when an option's record
gives none."""

SCHEDULE_LEGS_TICK: Final = Decimal("0.10")
"""SPX's legs' tick at ``SCHEDULE_PRICE``, which the spread at that price is sent off."""

SCHEDULE_HELD_PRICE: Final = (SCHEDULE_PRICE / SCHEDULE_LEGS_TICK).to_integral_value(
    ROUND_CEILING
) * SCHEDULE_LEGS_TICK
"""The most the spread at ``SCHEDULE_PRICE`` may rest at: Robinhood may re-price it up to its
legs' tick."""

LEG_MOVE_FLOOR: Final = Decimal("0.01")
"""The least :func:`adverse_spread_quote` moves a leg's quote: a cent, for a leg whose bid
meets or crosses its ask."""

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


class PriceKept(enum.Enum):
    """Whether Robinhood's answers show the net price an order was sent with; the value is the
    word a line prints."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"
    """One of the answers shows no price."""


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


def far_enough(side: PriceSide, price: Decimal, quote: Quote) -> str | None:
    """Check that a price is far enough from the market to neither fill nor trigger.

    Args:
        side: The side of the market the price must be on.
        price: The price the order sends; for a stop-limit, its stop price.
        quote: The quote read just before the order.

    Returns:
        ``None`` when the price is at most half the bid (``BELOW``) or at least one and a
        half times the ask (``ABOVE``), the boundary itself passing; :data:`NO_QUOTE`
        when the bid or ask that check needs is absent; :data:`TOO_NEAR` otherwise.
    """
    with localcontext(_exact()):
        if side is PriceSide.BELOW:
            if quote.bid is None:
                return NO_QUOTE
            return None if price <= quote.bid * _HALF else TOO_NEAR
        if quote.ask is None:
            return NO_QUOTE
        return None if price >= quote.ask * _ONE_AND_A_HALF else TOO_NEAR


def stock_price(side: PriceSide, quote: Quote, tick: Decimal | None) -> Decimal | str:
    """Choose a stock order's far price, on the increment the library accepts.

    Args:
        side: The side of the market the price must be on.
        quote: The stock's quote.
        tick: The instrument's ``min_tick_size``, or ``None``.

    Returns:
        Half the bid shaped down (``BELOW``) or one and a half times the ask shaped up
        (``ABOVE``) by the library's ``shape_price``; :data:`NO_QUOTE` without the bid or
        ask needed; :data:`TOO_NEAR` when the shaped price is zero.
    """
    if side is PriceSide.BELOW:
        if quote.bid is None:
            return NO_QUOTE
        price = shape_price(_product(quote.bid, _HALF), "down", tick=tick)
    else:
        if quote.ask is None:
            return NO_QUOTE
        price = shape_price(_product(quote.ask, _ONE_AND_A_HALF), "up", tick=tick)
    return price or TOO_NEAR


def option_price(side: PriceSide, quote: Quote, ticks: OptionTickSchedule | None) -> Decimal | str:
    """Choose an option order's far price, on the option's tick.

    Args:
        side: ``BELOW`` for a buy limit, ``ABOVE`` for a buy stop.
        quote: The option's market data, read as a quote.
        ticks: The option's ``min_ticks``, or ``None``.

    Returns:
        ``BELOW``: half the bid, floored. ``ABOVE``: the greater of one and a half times the
        ask and the ask plus :data:`STOP_TICKS` of its tick, ceiled; the second keeps a stop
        on a contract of a few cents several ticks away. Either is on the tick ``band_tick``
        gives at the price itself, the tick the library checks it against. :data:`NO_QUOTE`
        without the bid or ask needed or a tick for it; :data:`TOO_NEAR` when the floored
        price is zero.
    """
    if side is PriceSide.BELOW:
        if quote.bid is None:
            return NO_QUOTE
        far = _product(quote.bid, _HALF)
    else:
        at_ask = None if quote.ask is None else band_tick(quote.ask, ticks)
        if quote.ask is None or at_ask is None:
            return NO_QUOTE
        with localcontext(_exact()):
            far = max(quote.ask * _ONE_AND_A_HALF, quote.ask + STOP_TICKS * at_ask[0])
    up = side is PriceSide.ABOVE
    chosen = band_tick(far, ticks)
    if chosen is None:
        return NO_QUOTE
    price = _on_step(far, chosen[0], up=up)
    if up:
        landed = band_tick(price, ticks)
        if landed is None:
            return NO_QUOTE
        price = _on_step(price, landed[0], up=True)
    return price or TOO_NEAR


def spread_quote(bought: Quote, sold: Quote) -> Quote:
    """Give a debit spread's own market, from the quotes of the leg it buys and the one it sells.

    Args:
        bought: The quote of the leg the spread buys.
        sold: The quote of the leg the spread sells.

    Returns:
        The bid the spread can be sold at, the bought leg's bid less the sold leg's ask, and
        the ask it can be bought at, the bought leg's ask less the sold leg's bid; each
        ``None`` when a price it needs is absent.
    """
    with localcontext(_exact()):
        bid = None if bought.bid is None or sold.ask is None else bought.bid - sold.ask
        ask = None if bought.ask is None or sold.bid is None else bought.ask - sold.bid
    return Quote(bid, ask)


def adverse_spread_quote(bought: Quote, sold: Quote) -> Quote:
    """Give a debit spread's market with each leg's quote moved against the spread by its width.

    A pick that still prices on this market leaves its price room for the legs' quotes to move
    before the step reads them again. A price that holds only on the quotes of the pick, as
    when the spread bids a cent or two or the legs' markets are dollars wide, is refused as too
    near the market once they move.

    Args:
        bought: The quote of the leg the spread buys.
        sold: The quote of the leg the spread sells.

    Returns:
        :func:`spread_quote` of the bought leg's bid and ask both lowered, and the sold leg's
        both raised, each by its own ask less its bid, at least :data:`LEG_MOVE_FLOOR`; no
        bid or ask when a leg lacks either, its width then unknown.
    """
    if bought.bid is None or bought.ask is None or sold.bid is None or sold.ask is None:
        return Quote(None, None)
    with localcontext(_exact()):
        down = max(bought.ask - bought.bid, LEG_MOVE_FLOOR)
        up = max(sold.ask - sold.bid, LEG_MOVE_FLOOR)
        moved_bought = Quote(bought.bid - down, bought.ask - down)
        moved_sold = Quote(sold.bid + up, sold.ask + up)
    return spread_quote(moved_bought, moved_sold)


def spread_price(quote: Quote) -> Decimal | str:
    """Choose a debit spread's far net price: half the spread's bid, floored to the cent.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.

    Returns:
        Half the bid floored to a whole cent; :data:`NO_QUOTE` without a bid;
        :data:`TOO_NEAR` when the bid is not above zero, as when the legs' quotes leave no
        debit, or when half of it is under a cent.
    """
    if quote.bid is None:
        return NO_QUOTE
    if quote.bid <= 0:
        return TOO_NEAR
    return step_price(PriceSide.BELOW, quote, SPREAD_TICK)


@dataclass(frozen=True)
class TicksAt:
    """The tick each of a spread's schedules gives at one net price.

    Attributes:
        bought: The tick of the leg the spread buys.
        sold: The tick of the leg it sells.
        multileg: The chain's multi-leg tick.
    """

    bought: Decimal
    sold: Decimal
    multileg: Decimal

    @property
    def legs(self) -> tuple[Decimal, Decimal]:
        """The two legs' ticks."""
        return (self.bought, self.sold)

    @property
    def every(self) -> tuple[Decimal, Decimal, Decimal]:
        """The legs' ticks and the multi-leg one."""
        return (self.bought, self.sold, self.multileg)

    @property
    def largest(self) -> Decimal:
        """The largest of the three."""
        return max(self.every)


@dataclass(frozen=True, kw_only=True)
class SpreadTicks:
    """The tick schedules a spread's net price may be held to: each leg's and the chain's.

    Its fields are keyword-only: all three share a type, so swapped positional values would
    type-check and change which tick a price must sit on.

    Attributes:
        bought: The ``min_ticks`` of the leg the spread buys, or ``None``.
        sold: The ``min_ticks`` of the leg it sells, or ``None``.
        multileg: The chain's ``min_ticks_multileg``, or ``None``.
    """

    bought: OptionTickSchedule | None
    sold: OptionTickSchedule | None
    multileg: OptionTickSchedule | None

    @classmethod
    def of(
        cls,
        *,
        bought: OptionInstrument,
        sold: OptionInstrument,
        multileg: OptionTickSchedule | None,
    ) -> "SpreadTicks":
        """The schedules of a spread on ``bought`` and ``sold`` under ``multileg``."""
        return cls(bought=bought.min_ticks, sold=sold.min_ticks, multileg=multileg)

    def at(self, price: Decimal) -> TicksAt | None:
        """The tick each schedule gives at ``price``; ``None`` when one gives none."""
        bought = band_tick(price, self.bought)
        sold = band_tick(price, self.sold)
        multileg = band_tick(price, self.multileg)
        if bought is None or sold is None or multileg is None:
            return None
        return TicksAt(bought=bought[0], sold=sold[0], multileg=multileg[0])


def ticked_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Choose a debit spread's far net price when every schedule gives a tick at it.

    Robinhood may re-price a net price to a tick, and :func:`most_spread` counts that only at a
    price each schedule gives a tick at, so a price no tick covers is refused rather than sent.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :func:`spread_price`'s price or refusal; :data:`NO_QUOTE` when a schedule gives no tick
        at that price.
    """
    price = spread_price(quote)
    if isinstance(price, str):
        return price
    return price if ticks.at(price) is not None else NO_QUOTE


def off_tick_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Choose a debit spread's far net price in whole cents, off and above every tick.

    The library holds a spread's net price to whole cents only; this price asks whether
    Robinhood holds it to a tick. It is off the tick each leg's schedule gives at that price
    and off the chain's multi-leg tick there, and above the largest of them, so it is never a
    cent or two under a five-cent tick.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :func:`spread_price`'s price when it meets that rule, else that price less a cent
        when that one does; :func:`spread_price`'s refusal; :data:`NO_QUOTE` when a schedule
        gives no tick for the price; :data:`OFF_TICK_NONE` when neither price meets it.
    """
    highest = spread_price(quote)
    if isinstance(highest, str):
        return highest
    with localcontext(_exact()):
        candidates = (highest, highest - SPREAD_TICK)
    for price in candidates:
        found = ticks.at(price)
        if found is None:
            return NO_QUOTE
        if all(_off_step(price, tick) for tick in found.every) and price > found.largest:
            return price
    return OFF_TICK_NONE


def on_tick_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Choose the on-tick control's net price: the off-tick price floored to every tick.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :func:`off_tick_spread_price`'s price floored to the largest of the three ticks at
        that price, so it is on each and below the off-tick price; that function's refusal;
        :data:`NO_QUOTE` when a schedule gives no tick at the floored price;
        :data:`ON_TICK_NONE` when the floored price isn't above zero or is off a tick there.
    """
    off_tick = off_tick_spread_price(quote, ticks)
    if isinstance(off_tick, str):
        return off_tick
    found = ticks.at(off_tick)
    if found is None:
        return NO_QUOTE
    price = _on_step(off_tick, found.largest, up=False)
    landed = ticks.at(price)
    if landed is None:
        return NO_QUOTE
    on_every_tick = price > 0 and not any(_off_step(price, tick) for tick in landed.every)
    return price if on_every_tick else ON_TICK_NONE


def schedule_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Give :data:`SCHEDULE_PRICE` as a debit spread's net price when it asks its question.

    Whether Robinhood takes the price, re-prices it or refuses it tells whether it holds a
    spread's net price to the chain's multi-leg tick or to its legs' ticks, so the price must be
    on the one and off the others, and far below the spread's market.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :data:`SCHEDULE_PRICE` when the multi-leg tick at that price divides it, neither leg's
        tick does, and it is at most :func:`spread_price`'s price; :data:`NO_QUOTE` when a
        schedule gives no tick there; :data:`SCHEDULE_NONE` when the ticks don't meet that
        rule; :func:`spread_price`'s refusal; :data:`TOO_NEAR` when its price is lower.
    """
    found = ticks.at(SCHEDULE_PRICE)
    if found is None:
        return NO_QUOTE
    on_multileg = not _off_step(SCHEDULE_PRICE, found.multileg)
    if not on_multileg or not all(_off_step(SCHEDULE_PRICE, tick) for tick in found.legs):
        return SCHEDULE_NONE
    highest = spread_price(quote)
    if isinstance(highest, str):
        return highest
    return SCHEDULE_PRICE if highest >= SCHEDULE_PRICE else TOO_NEAR


def price_kept(sent: Decimal, placed: Decimal | None, reread: Decimal | None) -> PriceKept:
    """Tell whether Robinhood kept the net price an order was sent with.

    Args:
        sent: The price the order sent.
        placed: The ``price`` of the order's placement answer, or ``None``.
        reread: The ``price`` of its last re-read, or ``None``.

    Returns:
        ``YES`` when both equal ``sent``, ``NO`` when both are present and either differs,
        ``UNKNOWN`` when either is absent.
    """
    if placed is None or reread is None:
        return PriceKept.UNKNOWN
    return PriceKept.YES if placed == sent and reread == sent else PriceKept.NO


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
        Half the bid floored to ``step`` (``BELOW``) or one and a half times the ask
        ceiled to it (``ABOVE``); :data:`NO_QUOTE` without the bid or ask needed;
        :data:`TOO_NEAR` when the price is zero.
    """
    if side is PriceSide.BELOW:
        if quote.bid is None:
            return NO_QUOTE
        price = _on_step(_product(quote.bid, _HALF), step, up=False)
    else:
        if quote.ask is None:
            return NO_QUOTE
        price = _on_step(_product(quote.ask, _ONE_AND_A_HALF), step, up=True)
    return price or TOO_NEAR


def most_limit(price: Decimal, quantity: Decimal) -> Decimal:
    """Give the most a limit buy can cost: ``price`` times ``quantity``."""
    return _product(price, quantity)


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
    return _product(_product(price, quantity), shares)


def held_price(price: Decimal, ticks: SpreadTicks) -> Decimal | None:
    """Give the most a spread sent at ``price`` may rest at if Robinhood re-prices it to a tick.

    Args:
        price: The net price sent.
        ticks: The spread's tick schedules.

    Returns:
        ``price`` raised to the next multiple of the largest tick the schedules give at it;
        ``None`` when one gives none, since then the re-price can't be counted.
    """
    found = ticks.at(price)
    return None if found is None else _on_step(price, found.largest, up=True)


def most_spread(
    price: Decimal,
    bought: OptionInstrument,
    sold: OptionInstrument,
    multileg: OptionTickSchedule | None,
) -> Decimal | None:
    """Give the most a debit spread sent at ``price`` can cost, a re-price included.

    Args:
        price: The net price sent.
        bought: The record of the leg the spread buys.
        sold: The record of the leg it sells.
        multileg: The chain's ``min_ticks_multileg``.

    Returns:
        :func:`held_price` times the larger of the two legs' multipliers (100 when neither
        gives one), for one spread; ``None`` when a schedule gives no tick at ``price``.
    """
    held = held_price(price, SpreadTicks.of(bought=bought, sold=sold, multileg=multileg))
    if held is None:
        return None
    multipliers = [
        leg.trade_value_multiplier for leg in (bought, sold) if leg.trade_value_multiplier
    ]
    return most_option(held, Decimal(1), max(multipliers, default=None))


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
    return _product(shape_price(ask, "up", tick=tick), quantity)


def most_by_dollar(amount: Decimal, step: Decimal, ask: Decimal) -> Decimal:
    """Give the most a by-dollar buy can cost: the amount and one quantity step at the ask.

    Args:
        amount: The dollar amount asked.
        step: The quantity step the buy may exceed the amount by:
            :data:`STOCK_QUANTITY_STEP` for a stock, the pair's increment for crypto.
        ask: The ask.

    Returns:
        ``amount`` plus ``step`` times ``ask``.
    """
    with localcontext(_exact()):
        return amount + step * ask


def settled_cash(account: Account) -> Decimal | None:
    """Read an account's settled cash: its cash less its funds not yet settled.

    Args:
        account: The gate account, read just before the buy.

    Returns:
        ``cash`` minus ``unsettled_funds``, or ``None`` when either is ``None``.
    """
    if account.cash is None or account.unsettled_funds is None:
        return None
    with localcontext(_exact()):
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


def fitting_lot(lots: Iterable[TaxLot], available: Decimal) -> TaxLot | None:
    """Choose the open lot the tax-lot sell may sell whole.

    Args:
        lots: The position's tax lots, in the read's order.
        available: The position's shares available for sells.

    Returns:
        The first lot that is selectable, has an id, and has a quantity available above
        zero and no more than ``available``; ``None`` when none does.
    """
    for candidate in lots:
        quantity = candidate.quantity_available
        if (
            candidate.is_selectable is True
            and candidate.open_lot_id
            and quantity is not None
            and 0 < quantity <= available
        ):
            return candidate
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


def is_refusal(exc: BaseException) -> bool:
    """Tell whether a write failed on Robinhood's refusal, which shows nothing was made.

    The one rule for every order and transfer: a 408 or 409 may answer a request Robinhood
    took, so an order answered so may be open and a transfer may have moved money.

    Args:
        exc: What the call raised.

    Returns:
        ``True`` for a ``RequestRefusedError`` whose status is from 400 to 499, other than 408
        and 409.
    """
    status = exc.status if isinstance(exc, RequestRefusedError) else None
    if status in {HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT}:
        return False
    return (
        status is not None and HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR
    )


def refuses_the_request(exc: BaseException) -> bool:
    """Tell whether Robinhood's refusal is about the request itself, so it can answer a step.

    A 401 refuses the caller's session or keys and a 429 the caller's rate: neither says
    anything about the order or transfer sent.

    Args:
        exc: What the call raised.

    Returns:
        ``True`` for a refusal (:func:`is_refusal`) other than 401 and 429.
    """
    status = exc.status if isinstance(exc, RequestRefusedError) else None
    return is_refusal(exc) and status not in {HTTPStatus.UNAUTHORIZED, HTTPStatus.TOO_MANY_REQUESTS}


def sent_nothing(exc: BaseException) -> bool:
    """Tell whether a failed order or account write is known to have changed nothing.

    Args:
        exc: What the call raised after its request was approved.

    Returns:
        ``True`` for a 4xx refusal (:func:`is_refusal`) or a send that never connected.
    """
    # A 5xx, 503 included, can come from a gateway after Robinhood took the request, and a
    # timeout, a broken connection or an unreadable answer may follow one it took.
    return is_refusal(exc) or (isinstance(exc, RequestFailedError) and unsent(exc))


def _product(left: Decimal, right: Decimal) -> Decimal:
    with localcontext(_exact()):
        return left * right


def _on_step(value: Decimal, step: Decimal, *, up: bool) -> Decimal:
    with localcontext(_exact()):
        quotient, remainder = divmod(value, step)
        if up and remainder:
            quotient += 1
        return quotient * step


def _off_step(value: Decimal, step: Decimal) -> bool:
    with localcontext(_exact()):
        return value % step != 0


def _exact() -> Context:
    # Far more digits than any price or quantity holds; Inexact traps, so a step that
    # couldn't be exact raises instead of rounding. Every field is set, so the caller's
    # context isn't read.
    return Context(
        prec=100,
        rounding=ROUND_HALF_EVEN,
        Emin=MIN_EMIN,
        Emax=MAX_EMAX,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[Inexact, InvalidOperation, DivisionByZero, Overflow],
    )


def required_id(value: str | None) -> str:
    """Give an order id the run has already checked is present.

    Raises:
        RuntimeError: The id is missing after all, a fault in the tool, not Robinhood's answer.
    """
    if not value:
        msg = "an order id the run checked is missing"
        raise RuntimeError(msg)
    return value
