"""Exact increment arithmetic every order area shares.

Each step runs in a decimal context of its own, built by :func:`sized_context`: it reads
nothing from the caller's context, is sized from its operands so that products, sums and
remainders are exact, and traps ``Inexact``, so a step that couldn't be exact raises instead
of rounding. The caller's precision, rounding, traps and flags are neither read nor changed.

The operands' ranges are each caller's to check, with its own messages: :func:`is_multiple`
checks none.

>>> places(Decimal("0.38000")), places(Decimal("1E+3"))
(2, 0)
>>> is_multiple(Decimal("1.60"), Decimal("0.05"))
True
"""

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


def places(value: Decimal) -> int:
    """Count a value's decimal places, trailing zeros dropped.

    Args:
        value: A finite value.

    Returns:
        The number of digits after the point once trailing zeros are dropped.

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


def is_multiple(value: Decimal, step: Decimal) -> bool:
    """Tell whether a value is a whole multiple of a step.

    Callers refuse a step of zero or below, and any other operand outside their range, before
    calling: a zero step raises a decimal ``ArithmeticError`` here.

    Args:
        value: A finite value.
        step: A finite step, greater than zero.

    Returns:
        ``True`` when ``value`` divided by ``step`` leaves an exact remainder of zero.

    Raises:
        ValueError: An operand isn't finite.

    >>> is_multiple(Decimal("1.60"), Decimal("0.05"))
    True
    """
    with localcontext(sized_context(value, step)):
        return not value % step


def sized_context(*operands: Decimal) -> Context:
    """Build the context a step over these operands runs in.

    Args:
        *operands: The step's finite operands.

    Returns:
        A context sized so that every integer quotient, remainder and product of the
        operands is exact, trapping ``Inexact``, ``InvalidOperation``, ``DivisionByZero`` and
        ``Overflow``.

    Raises:
        ValueError: An operand isn't finite.
    """
    return exact_context(
        _precision(*operands), [Inexact, InvalidOperation, DivisionByZero, Overflow]
    )


def exact_context(precision: int, traps: Iterable[type[DecimalException]]) -> Context:
    """Build a decimal context that reads nothing from the caller's.

    Every field is set, so neither the caller's context nor ``DefaultContext`` reaches it;
    only the precision and the traps vary between steps.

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
    # Every operand is a multiple of 10**-fraction below 10**top, so it has at most
    # top + fraction digits, and every integer quotient, remainder and product of two of them
    # has at most 2 * (top + fraction) + 1.
    # The margin over that bound means a slip in that count still gives the exact result
    # rather than raising Inexact, and extra digits change no exact result.
    # Ceiling: the precision grows with the spread of the operands' exponents, so an
    # absurd exponent costs memory in proportion; a digit cap waits for a report of it.
    top = max(0, *(operand.adjusted() for operand in operands)) + 1
    fraction = max(max(-finite_exponent(operand, "value"), 0) for operand in operands)
    return 2 * (top + fraction) + 4
