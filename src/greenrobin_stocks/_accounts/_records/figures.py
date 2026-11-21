"""Exact sums of ``Decimal`` values and their written form, whatever the caller's context.

A caller's ``decimal`` context (``decimal.getcontext().prec = 2``, say) must not change a
figure the library computes, as it changes none the model base reads.
"""

import decimal
from collections.abc import Iterable
from decimal import Decimal

# Products, sums and differences run here: any rounding raises instead of changing a digit.
EXACT = decimal.Context(prec=decimal.MAX_PREC, traps=[decimal.InvalidOperation, decimal.Inexact])


def exact_sum(values: Iterable[Decimal]) -> Decimal:
    """Add ``values`` exactly, in a context of its own.

    The sum runs at the largest precision, with ``Inexact`` trapped, so a sum that would
    have to round raises instead of changing a digit.

    Args:
        values: The values to add.

    Returns:
        Their exact sum; ``Decimal(0)`` for none.

    Raises:
        decimal.Inexact: The exact sum doesn't fit the largest precision.

    >>> exact_sum([Decimal("0.10"), Decimal("0.0333")])
    Decimal('0.1333')
    >>> exact_sum([])
    Decimal('0')
    """
    with decimal.localcontext(EXACT):
        return sum(values, Decimal(0))


def written(value: Decimal) -> str:
    """Write ``value`` as a plain decimal string, never in exponent form.

    Args:
        value: The value to write.

    Returns:
        Its digits, with a decimal point where it has places.

    >>> written(Decimal("1E-7"))
    '0.0000001'
    >>> written(Decimal("0.10"))
    '0.10'
    """
    return format(value, "f")
