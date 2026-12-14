"""Exact increment and sizing arithmetic for crypto orders.

A caller's price or quantity is sent as given or refused, never rounded: these functions
only check it (:func:`is_multiple`) and compute the library's own values, a market price
on the pair's price increment (:func:`round_up`, :func:`round_down`), a by-dollar quantity
on its quantity step (:func:`by_dollar_quantity`) and the shortest form a computed value
is sent in (:func:`shortest`). Each result is exact.

Every call runs in a decimal context of its own from ``_orders.increments``, sized from its
operands' digits and trapping ``Inexact`` and ``InvalidOperation``, never the caller's:
whatever the caller's precision, rounding or traps, the result is the same, and a step that
couldn't be exact raises an ``ArithmeticError`` instead of rounding.

Each operand is a ``Decimal`` and must be finite; ``step`` and ``reference`` must be
greater than zero, and ``value`` and ``amount`` zero or greater. Anything else raises the
built-in ``ValueError`` naming the argument. Order code passes only checked positive
values, so the refusal marks a library defect.
"""

from decimal import Decimal, localcontext

from greenrobin_stocks._orders import increments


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
    return increments.is_multiple(value, step)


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
    with localcontext(increments.sized_context(value, step)):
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
    with localcontext(increments.sized_context(value, step)):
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
        ``amount`` or more.

    Raises:
        ValueError: An operand is not finite, or outside the range above.
        ArithmeticError: The result failed its exact check against ``amount`` at
            ``reference``, a library defect.

    >>> by_dollar_quantity(
    ...     Decimal("1"), Decimal("0.05555555"), Decimal("0.100000000000000000")
    ... )
    Decimal('18.100000000000000000')
    """
    _check_value("amount", amount)
    _check_positive("reference", reference)
    _check_positive("step", step)
    with localcontext(increments.sized_context(amount, reference, step)):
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
    with localcontext(increments.sized_context(value)):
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
