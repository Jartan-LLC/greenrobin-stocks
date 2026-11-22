"""Exact increment and sizing arithmetic for crypto orders.

A caller's price or quantity is sent as given or refused, never rounded: these functions
only check it (:func:`is_multiple`) and compute the library's own values, a market price
on the pair's price increment (:func:`round_up`, :func:`round_down`), a by-dollar quantity
on its quantity step (:func:`by_dollar_quantity`) and the shortest form a computed value
is sent in (:func:`shortest`). Each result is exact.

Every call runs in a decimal context of its own, sized from its operands' digits and
trapping ``Inexact`` and ``InvalidOperation``, never the caller's: whatever the caller's
precision, rounding or traps, the result is the same, and a step that couldn't be exact
raises an ``ArithmeticError`` instead of rounding.

Each operand is a ``Decimal`` and must be finite; ``step`` and ``reference`` must be
greater than zero, and ``value`` and ``amount`` zero or greater. Anything else raises the
built-in ``ValueError`` naming the argument. Order code passes only checked positive
values, so the refusal marks a library defect.
"""

from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    localcontext,
)
from typing import cast


def is_multiple(value: Decimal, step: Decimal) -> bool:
    """Tell whether a value is a whole multiple of a step.

    Args:
        value: The value checked, zero or greater.
        step: The step, greater than zero.

    Returns:
        ``True`` when ``value`` divided by ``step`` leaves an exact remainder of zero.

    Raises:
        ValueError: An operand is not finite, or outside the range above.
    """
    _check_value("value", value)
    _check_positive("step", step)
    with localcontext(_context(value, step)):
        return not value % step


def round_up(value: Decimal, step: Decimal) -> Decimal:
    """Round a value up to the next whole multiple of a step.

    Args:
        value: The value rounded, zero or greater.
        step: The step, greater than zero.

    Returns:
        The smallest whole multiple of ``step`` that is ``value`` or more.

    Raises:
        ValueError: An operand is not finite, or outside the range above.

    >>> round_up(Decimal("0.05555555"), Decimal("0.000001000000000000"))
    Decimal('0.055556000000000000')
    """
    _check_value("value", value)
    _check_positive("step", step)
    with localcontext(_context(value, step)):
        quotient, remainder = divmod(value, step)
        return (quotient + (1 if remainder else 0)) * step


def round_down(value: Decimal, step: Decimal) -> Decimal:
    """Round a value down to a whole multiple of a step.

    Args:
        value: The value rounded, zero or greater.
        step: The step, greater than zero.

    Returns:
        The largest whole multiple of ``step`` that is ``value`` or less.

    Raises:
        ValueError: An operand is not finite, or outside the range above.

    >>> round_down(Decimal("0.05555555"), Decimal("0.000001000000000000"))
    Decimal('0.055555000000000000')
    """
    _check_value("value", value)
    _check_positive("step", step)
    with localcontext(_context(value, step)):
        quotient, _ = divmod(value, step)
        return quotient * step


def by_dollar_quantity(amount: Decimal, reference: Decimal, step: Decimal) -> Decimal:
    """Size a by-dollar order: the fewest whole steps worth at least the amount.

    Args:
        amount: The dollar amount asked, zero or greater.
        reference: The price the quantity is measured at, greater than zero.
        step: The pair's quantity step, greater than zero.

    Returns:
        The smallest whole multiple of ``step`` whose value at ``reference`` is
        ``amount`` or more. It is never under the amount at ``reference``, and over it by
        less than one step at ``reference``; both bounds are checked by exact
        multiplication before the quantity is returned.

    Raises:
        ValueError: An operand is not finite, or outside the range above.
        ArithmeticError: A bound check failed, a library defect.

    >>> by_dollar_quantity(
    ...     Decimal("1"), Decimal("0.05555555"), Decimal("0.100000000000000000")
    ... )
    Decimal('18.100000000000000000')
    """
    _check_value("amount", amount)
    _check_positive("reference", reference)
    _check_positive("step", step)
    with localcontext(_context(amount, reference, step)):
        quotient, remainder = divmod(amount, step * reference)
        quantity = (quotient + (1 if remainder else 0)) * step
        if not (quantity * reference >= amount > (quantity - step) * reference):
            raise ArithmeticError("by-dollar quantity bound failed")
        return quantity


def shortest(value: Decimal) -> Decimal:
    """Drop a computed value's trailing zeros, keeping the same number.

    Args:
        value: The value, zero or greater.

    Returns:
        The equal ``Decimal`` with the fewest digits; ``format(result, "f")`` writes it
        with no exponent.

    Raises:
        ValueError: ``value`` is not finite, or is negative.

    >>> format(shortest(Decimal("0.055556000000000000")), "f")
    '0.055556'
    >>> format(shortest(Decimal("20.0")), "f")
    '20'
    """
    _check_value("value", value)
    with localcontext(_context(value)):
        return value.normalize()


def _check_finite(name: str, operand: Decimal) -> None:
    if not operand.is_finite():
        raise ValueError(f"{name} must be finite; got {operand}")


def _check_value(name: str, operand: Decimal) -> None:
    _check_finite(name, operand)
    if operand < 0:
        raise ValueError(f"{name} must be zero or greater; got {operand}")


def _check_positive(name: str, operand: Decimal) -> None:
    _check_finite(name, operand)
    if operand <= 0:
        raise ValueError(f"{name} must be greater than zero; got {operand}")


def _precision(*operands: Decimal) -> int:
    # Every operand is a multiple of 10**-places below 10**top, so every quotient,
    # remainder and product these functions form has at most 2 * digits + 1 digits.
    # This returns 2 * digits + 4, a margin over that bound: a slip in that count still
    # gives the exact result rather than raising Inexact, and extra digits change no exact
    # result.
    # Ceiling: the precision grows with the spread of the operands' exponents, so an
    # absurd exponent costs memory in proportion; a digit cap waits for a report of it.
    top = max(0, *(operand.adjusted() for operand in operands)) + 1
    # Finite operands only (checked first), whose exponent is an int.
    lowest = min(cast(int, operand.as_tuple().exponent) for operand in operands)
    digits = top + max(-lowest, 0)
    return 2 * digits + 4


def _context(*operands: Decimal) -> Context:
    # Every field is set, so neither the caller's context nor DefaultContext reaches it.
    return Context(
        prec=_precision(*operands),
        rounding=ROUND_HALF_EVEN,
        Emin=MIN_EMIN,
        Emax=MAX_EMAX,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[Inexact, InvalidOperation, DivisionByZero, Overflow],
    )
