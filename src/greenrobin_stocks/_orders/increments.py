"""Exact increment arithmetic every order area shares.

Each step runs in a decimal context of its own, built by :func:`sized_context`: it reads
nothing from the caller's context, is sized from its operands so that products, sums and
remainders are exact, and traps ``Inexact``, so a step that couldn't be exact raises instead
of rounding. The caller's precision, rounding, traps and flags are neither read nor changed.

:func:`is_multiple` checks no operand's range: its callers do, with their own messages. The
sizing helpers, :func:`round_up`, :func:`round_down` and :func:`by_dollar_quantity`, check
their own through :func:`check_value` and :func:`check_positive`: each operand must be
finite, a step or reference greater than zero, a value or amount zero or greater, and anything
else raises the built-in ``ValueError`` naming the argument. :func:`places`, :func:`is_multiple`,
:func:`sized_context` and :func:`finite_exponent` refuse an operand that isn't finite the same
way. Order code passes only checked values, so a ``ValueError`` from any function here marks a
library defect, and its message says so.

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

# Ends the message of a check that fails only through a defect in this library.
REPORT_BUG = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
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
    check_value("value", value)
    check_positive("step", step)
    with localcontext(sized_context(value, step)):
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
    check_value("value", value)
    check_positive("step", step)
    with localcontext(sized_context(value, step)):
        quotient, _ = divmod(value, step)
        return quotient * step


def by_dollar_quantity(amount: Decimal, reference: Decimal, step: Decimal) -> Decimal:
    """Size a by-dollar order: the fewest whole steps worth at least the amount.

    Args:
        amount: The dollar amount asked, zero or greater.
        reference: The price the quantity is measured at, greater than zero.
        step: The quantity step, greater than zero.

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
    check_value("amount", amount)
    check_positive("reference", reference)
    check_positive("step", step)
    with localcontext(sized_context(amount, reference, step)):
        quotient, remainder = divmod(amount, step * reference)
        quantity = (quotient + (1 if remainder else 0)) * step
        if not (quantity * reference >= amount > (quantity - step) * reference):
            msg = (
                "the by-dollar quantity isn't the smallest multiple of the step worth at least "
                f"the amount; {REPORT_BUG}"
            )
            raise ArithmeticError(msg)
        return quantity


def check_value(name: str, operand: Decimal) -> None:
    """Refuse an operand that isn't finite, or is negative.

    Args:
        name: The argument's name, for the message.
        operand: The operand checked.

    Raises:
        ValueError: ``operand`` isn't finite, or is below zero.
    """
    _check_finite(name, operand)
    if operand < 0:
        msg = f"{name} must be zero or greater, not {operand}; {REPORT_BUG}"
        raise ValueError(msg)


def check_positive(name: str, operand: Decimal) -> None:
    """Refuse an operand that isn't finite, or isn't greater than zero.

    Args:
        name: The argument's name, for the message.
        operand: The operand checked.

    Raises:
        ValueError: ``operand`` isn't finite, or is zero or below.
    """
    _check_finite(name, operand)
    if operand <= 0:
        msg = f"{name} must be greater than zero, not {operand}; {REPORT_BUG}"
        raise ValueError(msg)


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
        msg = f"{name} must be finite, not {value}; {REPORT_BUG}"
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


def _check_finite(name: str, operand: Decimal) -> None:
    if not operand.is_finite():
        msg = f"{name} must be finite, not {operand}; {REPORT_BUG}"
        raise ValueError(msg)
