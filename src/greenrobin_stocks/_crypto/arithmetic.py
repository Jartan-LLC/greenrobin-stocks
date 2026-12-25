"""Exact increment checks and formatting for crypto orders.

A caller's price or quantity is sent as given or refused, never rounded: :func:`is_multiple`
only checks it, and :func:`shortest` gives the shortest form a value the library computed is
sent in.

Every call runs in a decimal context of its own from ``_orders.increments``, never the
caller's, so the caller's precision, rounding or traps don't change the result, and a step that
couldn't be exact raises an ``ArithmeticError`` instead of rounding. Order code passes only
checked positive values, so a ``ValueError`` for an operand marks a library defect.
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
    increments.check_value("value", value)
    increments.check_positive("step", step)
    return increments.is_multiple(value, step)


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
    increments.check_value("value", value)
    with localcontext(increments.sized_context(value)):
        return value.normalize()
