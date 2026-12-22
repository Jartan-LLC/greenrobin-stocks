"""A debit spread's net price, the tick schedules it is held to and the most it may cost.

A spread's net price is a whole cent, priced on its spread's own market from the legs'
quotes, and checked again with each leg's quote moved against it
(:func:`adverse_spread_quote`). Each step's price sits on, off or above the ticks its legs'
and its chain's multi-leg schedules give (:class:`SpreadTicks`), and the most it may cost
counts a re-price to the largest of them. A function that can refuse returns the price or
the refusal's words. An order's price is read against the one sent (:func:`price_kept`).
"""

import enum
from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    Decimal,
    localcontext,
)
from typing import Final

from greenrobin_stocks import (
    OptionInstrument,
    OptionTickSchedule,
)
from greenrobin_stocks._option_orders._placement.ticks import band_tick
from tests.integration.final_gate.exact import exact_context, off_step, on_step
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    TOO_NEAR,
    PriceSide,
    Quote,
    most_option,
    step_price,
)

SPREAD_TICK: Final = Decimal("0.01")
"""The step a spread's net price is chosen in: a whole cent, the finest the library takes."""

SCHEDULE_PRICE: Final = Decimal("3.05")
"""The net price of the spread that tells the tick schedules apart: on SPX at $3.00 and above,
on the chain's five-cent multi-leg tick and off its legs' ten-cent tick."""

SCHEDULE_LEGS_TICK: Final = Decimal("0.10")
"""SPX's legs' tick at 3.00 and above, which the spreads at ``SCHEDULE_PRICE`` and
``OFF_TICK_PRICE`` are sent off."""

SCHEDULE_HELD_PRICE: Final = (SCHEDULE_PRICE / SCHEDULE_LEGS_TICK).to_integral_value(
    ROUND_CEILING
) * SCHEDULE_LEGS_TICK
"""The most the spread at ``SCHEDULE_PRICE`` may rest at: Robinhood may re-price it up to its
legs' tick."""

OFF_TICK_PRICE: Final = Decimal("3.03")
"""The net price of the spread the library is expected to refuse before sending: off SPX's
five-cent multi-leg tick, which the library holds a net price to at any price, and, at $3.00 and
above, off its legs' ten-cent tick."""

OFF_TICK_HELD_PRICE: Final = (OFF_TICK_PRICE / SCHEDULE_LEGS_TICK).to_integral_value(
    ROUND_CEILING
) * SCHEDULE_LEGS_TICK
"""The most the spread at ``OFF_TICK_PRICE`` would rest at were it sent: Robinhood may re-price
a spread up to its legs' tick."""

LEG_MOVE_FLOOR: Final = Decimal("0.01")
"""The least :func:`adverse_spread_quote` moves a leg's quote: a cent, for a leg whose bid
meets or crosses its ask."""

OFF_TICK_NONE: Final = "no whole-cent price off and above the legs' and the multi-leg tick"
ON_TICK_NONE: Final = "no price on every tick below the off-tick one"
SCHEDULE_NONE: Final = "3.05 isn't on the multi-leg tick and off each leg's tick"
OFF_TICK_PRICE_NONE: Final = f"{OFF_TICK_PRICE} isn't off the multi-leg tick and each leg's tick"
NO_TICK: Final = "no tick at the net price to count a re-price by"
"""Why a spread is skipped when a schedule gives no tick at its net price, so the most it may
cost after a re-price isn't known."""


class PriceKept(enum.Enum):
    """Whether Robinhood's answers show the net price an order was sent with; the value is the
    word a line prints."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"
    """One of the answers shows no price."""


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
    with localcontext(exact_context()):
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
    with localcontext(exact_context()):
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
    """Choose a debit spread's far net price, floored to the largest tick its schedules give.

    The library refuses a net price off its chains' multi-leg tick before sending it, so the
    price sits on the coarser of that tick and the legs' ticks. Robinhood may re-price a net
    price to a tick, and :func:`most_spread` counts that only at a price each schedule gives a
    tick at, so a price no tick covers is refused rather than sent.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :func:`spread_price`'s price floored to the largest tick the schedules give at it;
        that function's refusal; :data:`NO_QUOTE` when a schedule gives no tick at that price;
        :data:`TOO_NEAR` when the floored price isn't above zero.
    """
    highest = spread_price(quote)
    if isinstance(highest, str):
        return highest
    found = ticks.at(highest)
    if found is None:
        return NO_QUOTE
    price = on_step(highest, found.largest, up=False)
    return price if price > 0 else TOO_NEAR


def off_tick_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Choose a debit spread's far net price in whole cents, off and above every tick.

    The on-tick control floors it to every tick (:func:`on_tick_spread_price`), and the control's
    pick prices its pairs by it. It is off the tick each leg's schedule gives at that price and
    off the chain's multi-leg tick there, and above the largest of them, so it is never a cent or
    two under a five-cent tick.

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
    with localcontext(exact_context()):
        candidates = (highest, highest - SPREAD_TICK)
    for price in candidates:
        found = ticks.at(price)
        if found is None:
            return NO_QUOTE
        if all(off_step(price, tick) for tick in found.every) and price > found.largest:
            return price
    return OFF_TICK_NONE


def off_tick_step_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Give :data:`OFF_TICK_PRICE` as a debit spread's net price when it asks its question.

    The library refuses a net price off its chain's multi-leg tick before sending it, at any
    price, so the step's price must be off that tick for the refusal to be its answer; the step
    also keeps it off the legs' tick.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :data:`OFF_TICK_PRICE` when no tick at that price divides it and
        :data:`OFF_TICK_HELD_PRICE` is at most :func:`spread_price`'s price; :data:`NO_QUOTE`
        when a schedule gives no tick there; :data:`OFF_TICK_PRICE_NONE` when a tick divides it;
        :func:`spread_price`'s refusal; :data:`TOO_NEAR` when its price is lower.
    """
    found = ticks.at(OFF_TICK_PRICE)
    if found is None:
        return NO_QUOTE
    if not all(off_step(OFF_TICK_PRICE, tick) for tick in found.every):
        return OFF_TICK_PRICE_NONE
    return _fixed_spread_price(quote, OFF_TICK_PRICE, OFF_TICK_HELD_PRICE)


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
    price = on_step(off_tick, found.largest, up=False)
    landed = ticks.at(price)
    if landed is None:
        return NO_QUOTE
    on_every_tick = price > 0 and not any(off_step(price, tick) for tick in landed.every)
    return price if on_every_tick else ON_TICK_NONE


def schedule_spread_price(quote: Quote, ticks: SpreadTicks) -> Decimal | str:
    """Give :data:`SCHEDULE_PRICE` as a debit spread's net price when it asks its question.

    Whether Robinhood takes the price, re-prices it or refuses it tells whether it holds a
    spread's net price to the chain's multi-leg tick or to its legs' ticks, so the price must be
    on the one and off the others, and far below the spread's market at the price it may be
    re-priced to, :data:`SCHEDULE_HELD_PRICE`.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        ticks: The spread's tick schedules.

    Returns:
        :data:`SCHEDULE_PRICE` when the multi-leg tick at that price divides it, neither leg's
        tick does, and :data:`SCHEDULE_HELD_PRICE` is at most :func:`spread_price`'s price;
        :data:`NO_QUOTE` when a schedule gives no tick there; :data:`SCHEDULE_NONE` when the
        ticks don't meet that rule; :func:`spread_price`'s refusal; :data:`TOO_NEAR` when its
        price is lower.
    """
    found = ticks.at(SCHEDULE_PRICE)
    if found is None:
        return NO_QUOTE
    on_multileg = not off_step(SCHEDULE_PRICE, found.multileg)
    if not on_multileg or not all(off_step(SCHEDULE_PRICE, tick) for tick in found.legs):
        return SCHEDULE_NONE
    return _fixed_spread_price(quote, SCHEDULE_PRICE, SCHEDULE_HELD_PRICE)


def _fixed_spread_price(quote: Quote, price: Decimal, held: Decimal) -> Decimal | str:
    """Give a fixed net price while ``held``, the price it may be re-priced to, is far enough.

    Args:
        quote: The spread's own market, from :func:`spread_quote`.
        price: The fixed net price.
        held: The most it may rest at after a re-price.

    Returns:
        ``price`` when ``held`` is at most :func:`spread_price`'s price; that function's
        refusal; :data:`TOO_NEAR` when its price is lower.
    """
    highest = spread_price(quote)
    if isinstance(highest, str):
        return highest
    return price if highest >= held else TOO_NEAR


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
    return None if found is None else on_step(price, found.largest, up=True)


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
