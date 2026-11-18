"""A holding's computed values: 3.4.16's formulas, exact, unrounded, in contexts of their own.

A caller's ``decimal`` context (``decimal.getcontext().prec = 2``, say) must not change a
figure the library computes. Products, sums and differences run in ``EXACT``, where any
rounding would raise instead of changing a digit; each quotient runs in ``QUOTIENT``, the
full precision of ``Decimal`` division. Each formula returns ``None`` when an input it
needs is ``None``, and never raises for an absent input.
"""

import decimal
from decimal import Decimal

EXACT = decimal.Context(prec=decimal.MAX_PREC, traps=[decimal.InvalidOperation, decimal.Inexact])
QUOTIENT = decimal.Context(
    prec=28,
    rounding=decimal.ROUND_HALF_EVEN,
    traps=[decimal.InvalidOperation, decimal.DivisionByZero],
)
_HUNDRED = Decimal(100)


def _divided(numerator: Decimal, denominator: Decimal) -> Decimal:
    with decimal.localcontext(QUOTIENT):
        return numerator / denominator


def equity(quantity: Decimal | None, price: Decimal | None) -> Decimal | None:
    """A holding's value: ``quantity * price``.

    >>> equity(Decimal("2"), Decimal("5.00"))
    Decimal('10.00')
    >>> equity(Decimal("2"), None) is None
    True
    """
    if quantity is None or price is None:
        return None
    with decimal.localcontext(EXACT):
        return quantity * price


def equity_change(
    quantity: Decimal | None, price: Decimal | None, average_buy_price: Decimal | None
) -> Decimal | None:
    """A holding's gain or loss: ``quantity * price - quantity * average_buy_price``.

    >>> equity_change(Decimal("2"), Decimal("5.00"), Decimal("4.00"))
    Decimal('2.00')
    """
    if quantity is None or price is None or average_buy_price is None:
        return None
    with decimal.localcontext(EXACT):
        return quantity * price - quantity * average_buy_price


def percent_change(price: Decimal | None, base: Decimal | None) -> Decimal | None:
    """The price change against ``base``, in percent: ``(price - base) * 100 / base``.

    ``0`` when ``base`` is ``0``, as in 3.4.16.

    >>> percent_change(Decimal("5.00"), Decimal("4.00"))
    Decimal('25')
    >>> percent_change(Decimal("5.00"), Decimal("0"))
    Decimal('0')
    """
    if price is None or base is None:
        return None
    if base == 0:
        return Decimal(0)
    with decimal.localcontext(EXACT):
        numerator = (price - base) * _HUNDRED
    return _divided(numerator, base)


def total_equity(equity: Decimal | None, extended_hours_equity: Decimal | None) -> Decimal | None:
    """An account's total equity: the larger of its equity and its extended-hours equity.

    ``equity`` alone when ``extended_hours_equity`` is ``None``.

    >>> total_equity(Decimal("1200.00"), Decimal("1000.00"))
    Decimal('1200.00')
    >>> total_equity(Decimal("1200.00"), None)
    Decimal('1200.00')
    """
    if equity is None:
        return None
    if extended_hours_equity is None:
        return equity
    return max(equity, extended_hours_equity)


def account_cash(cash: Decimal | None, uncleared_deposits: Decimal | None) -> Decimal | None:
    """An account's cash, as 3.4.16 counts it: ``cash + uncleared_deposits``.

    >>> account_cash(Decimal("150.00"), Decimal("50.00"))
    Decimal('200.00')
    """
    if cash is None or uncleared_deposits is None:
        return None
    with decimal.localcontext(EXACT):
        return cash + uncleared_deposits


def percentage(
    quantity: Decimal | None,
    price: Decimal | None,
    total: Decimal | None,
    cash: Decimal | None,
) -> Decimal | None:
    """A holding's share of its account: ``quantity * price * 100 / (total - cash)``.

    ``None`` when the denominator is ``0``.

    >>> percentage(Decimal("2"), Decimal("5.00"), Decimal("1200.00"), Decimal("200.00"))
    Decimal('1')
    >>> percentage(Decimal("3"), Decimal("1.00"), Decimal("7.00"), Decimal("0"))
    Decimal('42.85714285714285714285714286')
    """
    if quantity is None or price is None or total is None or cash is None:
        return None
    with decimal.localcontext(EXACT):
        denominator = total - cash
        numerator = quantity * price * _HUNDRED
    if denominator == 0:
        return None
    return _divided(numerator, denominator)


def written(value: Decimal) -> str:
    """Write ``value`` as a plain decimal string, never in exponent form.

    >>> written(Decimal("1E+2"))
    '100'
    >>> written(Decimal("10.00"))
    '10.00'
    """
    return format(value, "f")
