"""Option ticks, in exact arithmetic that ignores the caller's context.

A caller's price is never rounded here: these functions only tell whether it is on the
tick the option takes. An option's ``min_ticks`` gives ``below_tick`` for a price under
``cutoff_price`` and ``above_tick`` for one at or above it. Without a cutoff, a tick applies
only when the two are equal, since the band is then unknown; a tick absent, zero or
negative counts as absent. Where no tick applies, the price needs only whole cents, which
``checks.check_price`` checks before any request.

``places`` and ``is_multiple`` are the stock orders' ``places`` and ``on_tick``, so the
exactness rules live in one place: each remainder runs in a decimal context of its own,
sized from its operands and trapping ``Inexact``, and the caller's precision, rounding,
traps and flags are neither read nor changed. Each argument is a finite ``Decimal``: the
price is the one ``checks.check_price`` returned and the ticks come from the option model,
which reads only finite numbers. A comparison of two finite values reads no context.

>>> places(Decimal("0.350")), places(Decimal("2.0")), places(Decimal("1E+3"))
(2, 0, 0)
>>> is_multiple(Decimal("1.60"), Decimal("0.05"))
True
"""

from decimal import Decimal

from greenrobin_stocks._models.numeric_input import plain_decimal
from greenrobin_stocks._options import OptionTickSchedule
from greenrobin_stocks._stock_orders._placement.increments import on_tick as is_multiple
from greenrobin_stocks._stock_orders._placement.increments import places

__all__ = ["band_tick", "check_tick", "is_multiple", "places"]


def band_tick(
    price: Decimal, ticks: OptionTickSchedule | None
) -> tuple[Decimal, str | None] | None:
    """Choose the tick a price must be a multiple of, with the band that chose it.

    Args:
        price: A finite price.
        ticks: The option's ``min_ticks``, or ``None``.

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


def _tick(value: Decimal | None) -> Decimal | None:
    if value is None or not value.is_finite() or value <= 0:
        return None
    return value
