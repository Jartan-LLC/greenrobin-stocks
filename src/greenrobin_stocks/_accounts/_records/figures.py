"""Exact sums of ``Decimal`` values and their written form, whatever the caller's context.

A caller's ``decimal`` context (``decimal.getcontext().prec = 2``, say) changes no value
the model base reads, and must not change a figure the library computes either.
``build_from_figures`` builds a model from such figures, its ``.raw`` their written form.
"""

import decimal
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import TypeVar

from greenrobin_stocks._models.base import Model, build, set_at_construction

# Products, sums and differences run here: any rounding raises instead of changing a digit.
EXACT = decimal.Context(prec=decimal.MAX_PREC, traps=[decimal.InvalidOperation, decimal.Inexact])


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
