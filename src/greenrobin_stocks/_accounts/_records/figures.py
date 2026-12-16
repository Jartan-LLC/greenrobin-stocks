"""The account reads' exact ``Decimal`` arithmetic, whatever the caller's context.

A caller's ``decimal`` context (``decimal.getcontext().prec = 2``, say) changes no value
the model base reads, and must not change a figure the library computes either. Products,
sums and differences run in ``EXACT``; each quotient runs in ``QUOTIENT``, rounded half to
even to 28 significant digits. ``build_from_figures`` builds a model from such figures, its
``.raw`` their written form. Each holding formula returns ``None`` when an input it needs is
``None``, and never raises for an absent input.
"""

import decimal
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import TypeVar

from greenrobin_stocks._models.base import Model, build, set_at_construction

# Products, sums and differences run here: any rounding raises instead of changing a digit.
EXACT = decimal.Context(prec=decimal.MAX_PREC, traps=[decimal.InvalidOperation, decimal.Inexact])
QUOTIENT = decimal.Context(
    prec=28,
    rounding=decimal.ROUND_HALF_EVEN,
    traps=[decimal.InvalidOperation, decimal.DivisionByZero],
)


def exact_sum(values: Iterable[Decimal]) -> Decimal:
    """Add ``values`` exactly, in ``EXACT``, whatever the caller's context.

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


M = TypeVar("M", bound=Model)


def build_from_figures(model: type[M], values: Mapping[str, str | Decimal | None]) -> M:
    """Build ``model`` from typed values, its ``.raw`` the figures as written decimal strings.

    Each field reads what writing its value out and reading it back would give, with no
    string parsed: a ``Decimal`` is read as itself, a whole one with a positive exponent in
    its plain form, so ``Decimal("1E+2")`` reads as ``Decimal("100")``. A value the field's
    kind can't read, a figure past the number kind's exponent bound or not finite included,
    raises as ``build`` does.

    Args:
        model: The model class.
        values: The fields' values by name; text and ``None`` are kept as given.

    Returns:
        The model, whose ``.raw`` holds ``values``' keys in order, each ``Decimal`` written
        as ``written`` writes it.

    Raises:
        UnreadableFieldError: A value can't be read by its field's kind.

    >>> from greenrobin_stocks._accounts._records.dividends import DividendSummary
    >>> summary = build_from_figures(DividendSummary, {"dividend_rate": Decimal("1E+2")})
    >>> summary.dividend_rate, summary.raw["dividend_rate"]
    (Decimal('100'), '100')
    """
    result = build(model, {name: _as_read(value) for name, value in values.items()})
    raw = {
        name: written(value) if isinstance(value, Decimal) else value
        for name, value in values.items()
    }
    set_at_construction(result, raw=raw)
    return result


def _as_read(value: str | Decimal | None) -> str | Decimal | None:
    if not isinstance(value, Decimal):
        return value
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent <= 0:
        return value
    # A positive exponent reads as its plain form once written and read: 1E+2 as 100.
    return value.quantize(Decimal(1), context=EXACT)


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

    ``None`` when ``base`` is ``0``, where the change is undefined.

    >>> percent_change(Decimal("5.00"), Decimal("4.00"))
    Decimal('25')
    >>> percent_change(Decimal("5.00"), Decimal("0")) is None
    True
    """
    if price is None or base is None or base == 0:
        return None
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
    """An account's cash: ``cash + uncleared_deposits``.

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
