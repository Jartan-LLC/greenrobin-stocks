"""Price and quantity increments for stock orders, in exact arithmetic.

A caller's price or quantity is never rounded here: :func:`places`, :func:`on_band` and
:func:`on_tick` only tell whether it is on an increment Robinhood accepts. Values the library
computes itself (the market-buy collar, a trailing stop's prices, the quote fields, a
by-dollar quantity) are put on an increment by :func:`shape_price` and
:func:`dollar_quantity`, in the direction each order states.

A price below $1 takes at most :data:`BELOW_ONE_PLACES` decimal places, a price from $1 up at
most :data:`FROM_ONE_PLACES`, and, when the instrument has a ``min_tick_size``, a trading price
is a whole multiple of it. The below-$1 rule is applied at or below $0.01 too; as of 2026-11,
no live order has checked a price that low. A quantity takes at most :data:`QUANTITY_PLACES`
decimal places.
Places are counted on the value, so ``0.38000`` has 2.

Every step runs in a decimal context of its own, sized from its operands so that products,
sums and remainders are exact, and trapping ``Inexact``: the caller's precision, rounding,
traps and flags are neither read nor changed, and a step that couldn't be exact raises
instead of rounding. The only rounding is the choice of a neighbouring multiple in
:func:`shape_price` and :func:`dollar_quantity`, made by an exact remainder.

Each argument is a finite ``Decimal``: order code passes values its checks returned.

>>> str(shape_price(Decimal("0.381234"), "up"))
'0.3813'
>>> str(shape_price(Decimal("0.99995"), "up"))
'1.00'
>>> str(dollar_quantity(Decimal("1"), Decimal("353.56")))
'0.002829'
"""

import math
from collections.abc import Iterable
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    localcontext,
)
from typing import Final, Literal

Rounding = Literal["up", "down", "half_up"]
"""The direction a computed price moves to reach its increment: up, down, or the nearest,
a tie going up."""

QUANTITY_PLACES: Final = 6
"""The most decimal places a stock quantity takes."""

BELOW_ONE_PLACES: Final = 4
"""The most decimal places a price below $1 takes."""

FROM_ONE_PLACES: Final = 2
"""The most decimal places a price from $1 up takes."""

_QUANTITY_STEP: Final = Decimal(1).scaleb(-QUANTITY_PLACES)
_BUY_LIMIT_FACTOR: Final = Decimal("1.05")
_HUNDRED: Final = Decimal(100)


def places(value: Decimal) -> int:
    """Count a value's decimal places, trailing zeros dropped.

    Args:
        value: A finite value.

    Returns:
        The number of digits after the point once trailing zeros are dropped: ``0.38000``
        has 2, ``1.0000`` and ``1E+3`` have 0.

    Raises:
        ValueError: ``value`` isn't finite.

    >>> places(Decimal("0.38000")), places(Decimal("1E+3")), places(Decimal("0.0001"))
    (2, 0, 4)
    """
    exponent = finite_exponent(value, "value")
    digits = value.as_tuple().digits
    significant = len(digits)
    while significant and digits[significant - 1] == 0:
        significant -= 1
    if not significant:
        return 0
    return max(-(exponent + len(digits) - significant), 0)


def band_places(value: Decimal) -> int:
    """Give the most decimal places a price of this value takes.

    Args:
        value: A finite price.

    Returns:
        :data:`BELOW_ONE_PLACES` below $1, :data:`FROM_ONE_PLACES` from $1 up.
    """
    return BELOW_ONE_PLACES if value < 1 else FROM_ONE_PLACES


def on_band(value: Decimal) -> bool:
    """Tell whether a price has no more decimal places than its band takes.

    Args:
        value: A finite price.

    Returns:
        ``True`` when ``places(value) <= band_places(value)``.
    """
    return places(value) <= band_places(value)


def on_tick(value: Decimal, tick: Decimal) -> bool:
    """Tell whether a price is a whole multiple of the instrument's tick.

    Args:
        value: A finite price.
        tick: The instrument's ``min_tick_size``.

    Returns:
        ``True`` when ``value`` divided by ``tick`` leaves an exact remainder of zero.

    Raises:
        ValueError: ``tick`` isn't greater than zero.
    """
    _check_tick(tick)
    with localcontext(_context(value, tick)):
        return not value % tick


def shape_price(value: Decimal, rounding: Rounding, *, tick: Decimal | None = None) -> Decimal:
    """Put a computed price on the nearest increment in a direction.

    The result is the value nearest ``value`` in ``rounding``'s direction that passes the
    caller-price rule: its band's decimal places and, given a tick, a whole multiple of it.
    A result in the other band than ``value`` is on that band's increment
    (``0.99995`` up gives ``1.00``).

    Args:
        value: The computed price; a negative one takes the below-$1 band.
        rounding: ``"up"`` for the smallest passing price at or above ``value``,
            ``"down"`` for the largest at or below it, ``"half_up"`` for the nearer of the
            two, a tie going up.
        tick: The instrument's ``min_tick_size``, or ``None`` for the band alone.

    Returns:
        The price, written with exactly its band's decimal places (``0.3800``, ``1.00``).

    Raises:
        ValueError: ``tick`` is given and isn't greater than zero.

    >>> str(shape_price(Decimal("10.01"), "up", tick=Decimal("0.05")))
    '10.05'
    >>> str(shape_price(Decimal("0.381250"), "half_up"))
    '0.3813'
    """
    if tick is not None:
        _check_tick(tick)
    below = _band_step(BELOW_ONE_PLACES, tick)
    from_one = _band_step(FROM_ONE_PLACES, tick)
    if rounding == "up":
        result = _shape_up(value, below, from_one)
    elif rounding == "down":
        result = _shape_down(value, below, from_one)
    else:
        up = _shape_up(value, below, from_one)
        down = _shape_down(value, below, from_one)
        with localcontext(_context(value, up, down)):
            result = up if up - value <= value - down else down
    exponent = Decimal(1).scaleb(-band_places(result))
    with localcontext(_context(result, exponent)):
        return result.quantize(exponent)


def dollar_quantity(amount: Decimal, price: Decimal) -> Decimal:
    """Size a by-dollar order: the fewest quantity steps worth at least the amount.

    Args:
        amount: The dollar amount asked.
        price: The quote price the quantity is measured at.

    Returns:
        The smallest multiple of the quantity step, one unit in the last of
        :data:`QUANTITY_PLACES` places, whose value at ``price`` is ``amount`` or more,
        written with exactly that many places. It is never under the amount, and over it by
        less than one step times ``price``; both bounds are checked by exact multiplication
        before it is returned.

    Raises:
        ValueError: ``price`` isn't greater than zero.
        ArithmeticError: A bound check failed, a library defect.

    >>> str(dollar_quantity(Decimal("10"), Decimal("2.50")))
    '4.000000'
    """
    with localcontext(_context(amount, price, _QUANTITY_STEP)):
        if not price > 0:
            msg = f"price must be greater than zero, not {price}"
            raise ValueError(msg)
        quotient, remainder = divmod(amount, _QUANTITY_STEP * price)
        quantity = (quotient + (1 if remainder else 0)) * _QUANTITY_STEP
        if not quantity * price >= amount > (quantity - _QUANTITY_STEP) * price:
            msg = "by-dollar quantity bound failed"
            raise ArithmeticError(msg)
        return quantity.quantize(_QUANTITY_STEP)


def trailing_stop(last: Decimal, trail: Decimal, *, percentage: bool, sell: bool) -> Decimal:
    """Compute a trailing stop's stop price from the last trade price, unshaped.

    Args:
        last: The last trade price.
        trail: The caller's trail: an amount in dollars, or a percentage of ``last``.
        percentage: ``True`` when ``trail`` is a percentage.
        sell: ``True`` for a sell, whose stop is below ``last``; ``False`` for a buy,
            whose stop is above it.

    Returns:
        ``last`` minus the margin for a sell, plus it for a buy, exact; zero or negative
        for a sell whose trail reaches the price, which the caller refuses.

    >>> trailing_stop(Decimal("0.3811"), Decimal("50"), percentage=True, sell=True)
    Decimal('0.19055')
    """
    with localcontext(_context(last, trail, _HUNDRED)):
        margin = last * trail / _HUNDRED if percentage else trail
        return last - margin if sell else last + margin


def trailing_buy_limit(stop: Decimal, *, tick: Decimal | None) -> Decimal:
    """Compute a trailing buy's limit price from its shaped stop price.

    Args:
        stop: The trailing buy's stop price, already shaped.
        tick: The instrument's ``min_tick_size``, or ``None``.

    Returns:
        ``stop`` times the buy-limit factor, shaped up.

    Raises:
        ValueError: ``tick`` is given and isn't greater than zero.

    >>> str(trailing_buy_limit(Decimal("0.5716"), tick=None))
    '0.6002'
    """
    with localcontext(_context(stop, _BUY_LIMIT_FACTOR)):
        limit = stop * _BUY_LIMIT_FACTOR
    return shape_price(limit, "up", tick=tick)


def _check_tick(tick: Decimal) -> None:
    # The tick arithmetic assumes a tick greater than zero. Refusing any other fails every
    # price on that instrument rather than letting an order through without its tick check.
    if not tick.is_finite() or not tick > 0:
        msg = f"tick must be greater than zero, not {tick}"
        raise ValueError(msg)


def _band_step(band: int, tick: Decimal | None) -> Decimal:
    # The least common multiple of the band's increment and the tick, scaled to integers.
    unit = Decimal(1).scaleb(-band)
    if tick is None:
        return unit
    scale = max(band, places(tick))
    with localcontext(_context(tick, unit)):
        common = math.lcm(10 ** (scale - band), int(tick.scaleb(scale)))
        return Decimal(common).scaleb(-scale)


# Decimal's divmod truncates toward zero, so the remainder's sign picks the neighbour: a
# negative value, which only a quote side the order doesn't use gives, still reaches its
# true ceiling or floor.
def _ceiling(value: Decimal, step: Decimal) -> Decimal:
    with localcontext(_context(value, step)):
        quotient, remainder = divmod(value, step)
        return (quotient + (1 if remainder > 0 else 0)) * step


def _floor(value: Decimal, step: Decimal) -> Decimal:
    with localcontext(_context(value, step)):
        quotient, remainder = divmod(value, step)
        return (quotient - (1 if remainder < 0 else 0)) * step


def _shape_up(value: Decimal, below: Decimal, from_one: Decimal) -> Decimal:
    # The step from $1 up is a multiple of the step below it, so when no passing price
    # lies in [value, 1), the first one from $1 up is the next multiple of its own step.
    if band_places(value) == BELOW_ONE_PLACES:
        result = _ceiling(value, below)
        if band_places(result) == BELOW_ONE_PLACES:
            return result
    return _ceiling(value, from_one)


def _shape_down(value: Decimal, below: Decimal, from_one: Decimal) -> Decimal:
    if band_places(value) == BELOW_ONE_PLACES:
        return _floor(value, below)
    result = _floor(value, from_one)
    if band_places(result) == FROM_ONE_PLACES:
        return result
    # Nothing in [1, value] passes: the largest passing price below $1.
    one = Decimal(1)
    with localcontext(_context(one, below)):
        return _ceiling(one, below) - below


def exact_context(precision: int, traps: Iterable[type[DecimalException]]) -> Context:
    """Build a decimal context that reads nothing from the caller's.

    Every field is set, as ``_crypto/arithmetic.py``'s ``_context`` says why; only the
    precision and the traps vary between the stock-order steps.

    Args:
        precision: The context's precision.
        traps: The signals that raise.

    Returns:
        A new context with no flags set.
    """
    return Context(
        prec=precision,
        rounding=ROUND_HALF_EVEN,
        Emin=MIN_EMIN,
        Emax=MAX_EMAX,
        capitals=1,
        clamp=0,
        flags=[],
        traps=list(traps),
    )


def finite_exponent(value: Decimal, name: str) -> int:
    """Return a finite value's exponent.

    Args:
        value: The value.
        name: What the value is, for the message.

    Returns:
        The exponent of ``value`` as written.

    Raises:
        ValueError: ``value`` isn't finite.
    """
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int):
        msg = f"{name} must be finite, not {value}"
        raise ValueError(msg)
    return exponent


def _precision(*operands: Decimal) -> int:
    # The bound of ``_crypto/arithmetic.py``'s ``_precision``, which gives its reason and ceiling.
    top = max(0, *(operand.adjusted() for operand in operands)) + 1
    fraction = max(max(-finite_exponent(operand, "value"), 0) for operand in operands)
    return 2 * (top + fraction) + 4


def _context(*operands: Decimal) -> Context:
    return exact_context(
        _precision(*operands), [Inexact, InvalidOperation, DivisionByZero, Overflow]
    )
