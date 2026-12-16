"""Exact increment checks and formatting for crypto orders.

A caller's price or quantity is sent as given or refused, never rounded: :func:`is_multiple`
only checks it, and :func:`shortest` gives the shortest form a value the library computed is
sent in. The library's own values, a market price on the pair's price increment and a by-dollar
quantity on its quantity step, come from ``_orders.increments``'s ``round_up``, ``round_down``
and ``by_dollar_quantity``, shared with stock orders. Each result is exact.

Every call runs in a decimal context of its own from ``_orders.increments``, sized from its
operands' digits and trapping ``Inexact`` and ``InvalidOperation``, never the caller's:
whatever the caller's precision, rounding or traps, the result is the same, and a step that
couldn't be exact raises an ``ArithmeticError`` instead of rounding.

Each operand is a ``Decimal`` and must be finite; ``step`` must be greater than zero, and
``value`` zero or greater. Anything else raises the built-in ``ValueError`` naming the
argument. Order code passes only checked positive values, so the refusal marks a library
defect.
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
