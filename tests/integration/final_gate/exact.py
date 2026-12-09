"""Exact decimal arithmetic for the final gate's prices and costs.

Every product, floor and ceiling runs in a decimal context that raises rather than round, so
a step that couldn't be exact fails loudly instead of rounding a price or a cost.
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


def product(left: Decimal, right: Decimal) -> Decimal:
    """``left`` times ``right``, exactly."""
    with localcontext(exact_context()):
        return left * right


def on_step(value: Decimal, step: Decimal, *, up: bool) -> Decimal:
    """``value`` floored, or with ``up`` ceiled, to a multiple of ``step``, exactly."""
    with localcontext(exact_context()):
        quotient, remainder = divmod(value, step)
        if up and remainder:
            quotient += 1
        return quotient * step


def off_step(value: Decimal, step: Decimal) -> bool:
    """Whether ``value`` isn't a multiple of ``step``."""
    with localcontext(exact_context()):
        return value % step != 0


def exact_context() -> Context:
    """A decimal context that raises rather than round."""
    # Far more digits than any price or quantity holds; Inexact traps, so a step that
    # couldn't be exact raises instead of rounding. Every field is set, so the caller's
    # context isn't read.
    return Context(
        prec=100,
        rounding=ROUND_HALF_EVEN,
        Emin=MIN_EMIN,
        Emax=MAX_EMAX,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[Inexact, InvalidOperation, DivisionByZero, Overflow],
    )
