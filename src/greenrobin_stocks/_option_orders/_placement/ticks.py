"""Option ticks, in exact arithmetic that ignores the caller's context.

A caller's price is never rounded here: these functions only tell whether it is on the
tick the option takes. A tick schedule, an option's ``min_ticks`` or a chain's
``min_ticks_multileg``, gives ``below_tick`` for a price under ``cutoff_price`` and
``above_tick`` for one at or above it. Without a cutoff, a tick applies
only when the two are equal, since the band is then unknown; a tick absent, zero or
negative counts as absent. Where no tick applies, the price needs only whole cents, which
``checks.check_price`` checks before any request.

A single leg's price is checked on its option's tick (:func:`check_tick`). A spread's net price,
at any price, is checked on the ``min_ticks_multileg`` tick of each chain its legs sit on
(:func:`check_multileg_tick`), not on its legs' ticks: Robinhood holds a net price to that tick
both below and at or above 3.00, as live checks confirmed (a spread on the multi-leg tick and off
its legs' tick was accepted below 3.00, one off the multi-leg tick refused at or above 3.00).

``is_multiple`` is the order areas' shared function; ``_orders.increments`` states its
exactness rules. Each argument is a finite ``Decimal``: the price is the one
``checks.check_price`` returned and the ticks come from the option model, which reads only
finite numbers. A comparison of two finite values reads no context.
"""

from collections.abc import Iterable
from decimal import Decimal

from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._options import OptionTickSchedule
from greenrobin_stocks._orders.increments import is_multiple

__all__ = [
    "band_tick",
    "check_multileg_tick",
    "check_tick",
]


def band_tick(
    price: Decimal, ticks: OptionTickSchedule | None
) -> tuple[Decimal, str | None] | None:
    """Choose the tick a price must be a multiple of, with the band that chose it.

    Args:
        price: A finite price.
        ticks: An option's ``min_ticks`` or a chain's ``min_ticks_multileg``, or ``None``.

    Returns:
        ``(tick, band)`` for the price's band, ``band`` worded as ``"below 3.00"`` or
        ``"at or above 3.00"``; ``(tick, None)`` when the cutoff is absent and both ticks
        are equal; ``None`` when no tick applies.
    """
    if ticks is None:
        return None
    below, above, cutoff = _tick(ticks.below_tick), _tick(ticks.above_tick), ticks.cutoff_price
    if cutoff is not None:
        is_below = price < cutoff
        tick = below if is_below else above
        band = f"{'below' if is_below else 'at or above'} {plain_decimal(cutoff)}"
        return None if tick is None else (tick, band)
    if below is not None and above is not None and below == above:
        return below, None
    return None


def check_tick(price: Decimal, name: str, ticks: OptionTickSchedule | None) -> None:
    """Refuse a price that isn't a multiple of the tick its band takes.

    Example:
        >>> from greenrobin_stocks._models.base import build
        >>> schedule = build(
        ...     OptionTickSchedule,
        ...     {"below_tick": "0.05", "above_tick": "0.05", "cutoff_price": "1.55"},
        ... )
        >>> check_tick(Decimal("0.37"), "price", schedule)
        Traceback (most recent call last):
        ...
        ValueError: price is 0.37, not a multiple of the option's tick 0.05 for prices below 1.55

    Args:
        price: The caller's checked price.
        name: The caller's name for the price, shown verbatim.
        ticks: The found option's ``min_ticks``, or ``None``.

    Raises:
        ValueError: The price is off the tick; the message names the argument, its value,
            the tick and the band when there is a cutoff.
    """
    chosen = band_tick(price, ticks)
    if chosen is None:
        return
    tick, band = chosen
    if is_multiple(price, tick):
        return
    msg = f"{name} is {plain_decimal(price)}, not a multiple of the option's tick {plain_decimal(tick)}"
    if band is not None:
        msg += f" for prices {band}"
    raise ValueError(msg)


def check_multileg_tick(price: Decimal, schedules: Iterable[OptionTickSchedule | None]) -> None:
    """Refuse a net price off the multi-leg tick of a chain its legs sit on.

    Each schedule is one chain's ``min_ticks_multileg``, and its tick is the one
    :func:`band_tick` gives for the net price. The price must be a multiple of every such tick,
    whatever the price. A chain that gives none is left out, and with no chain giving one the
    price needs only the whole cents ``checks.check_price`` checked.

    Example:
        >>> from greenrobin_stocks._models.base import build
        >>> spxw = build(
        ...     OptionTickSchedule,
        ...     {"below_tick": "0.05", "above_tick": "0.05", "cutoff_price": "0.00"},
        ... )
        >>> check_multileg_tick(Decimal("3.05"), [spxw])
        >>> check_multileg_tick(Decimal("1.03"), [spxw, None])
        Traceback (most recent call last):
        ...
        ValueError: price is 1.03, not a multiple of the chain's multi-leg tick 0.05

    Args:
        price: The spread's checked net price.
        schedules: Each used chain's ``min_ticks_multileg``, or ``None``.

    Raises:
        ValueError: The net price is off a chain's multi-leg tick; the message names ``price``,
            its value and the largest tick it is off.
    """
    chosen = [band_tick(price, schedule) for schedule in schedules]
    off = [found[0] for found in chosen if found is not None and not is_multiple(price, found[0])]
    if not off:
        return
    msg = (
        f"price is {plain_decimal(price)}, not a multiple of the chain's multi-leg tick "
        f"{plain_decimal(max(off))}"
    )
    raise ValueError(msg)


def _tick(value: Decimal | None) -> Decimal | None:
    if value is None or not value.is_finite() or value <= 0:
        return None
    return value
