"""Stage 1 of a tax-lot sell, as placement numbers its stages, and the lot fields its body adds.

Every function here is pure. :func:`tax_lot_sale` runs placement's check sequence
(``check_order``) on the caller's arguments, with the lot list in its number step, and raises
the built-in ``TypeError`` or ``ValueError`` at the first refusal, before any request:

1. the symbol;
2. the numbers: ``lots``, a ``list`` or ``tuple``, not empty, each entry in order a mapping
   with exactly the keys ``open_lot_id`` and ``quantity``, its id a non-blank ``str``, trimmed,
   and its quantity a number greater than zero, then no trimmed id in two entries; then
   ``limit_price``, when given;
3. ``time_in_force``, then ``market_hours``;
4. the session rule;
5. each lot's quantity against the whole-share rule and the quantity-places rule, by order
   kind and session;
6. the limit price's band places;
7. the market-sell time-in-force rule.

An entry is named ``lots[<i>]`` and its quantity ``lots[<i>]["quantity"]``, ``<i>`` its index;
no message shows an ``open_lot_id`` value. The order's quantity is the lots' exact sum.
"""

import functools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, Inexact, InvalidOperation, Overflow, Rounded
from typing import Final, TypedDict, cast

from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._orders.increments import exact_context, finite_exponent
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._stock_orders._placement import (
    Asked,
    LimitSpec,
    MarketSpec,
    Numbers,
    check_order,
    check_positive,
)

LOT_KEYS: Final = ("open_lot_id", "quantity")
_KEYS_WORDS: Final = "the keys 'open_lot_id' and 'quantity'"


class TaxLotToSell(TypedDict):
    """One lot ``order_sell_tax_lot`` sells, both keys required.

    Attributes:
        open_lot_id: The lot's ``open_lot_id`` as ``get_tax_lots`` returns it; sent trimmed.
        quantity: The number of shares to sell from the lot, greater than zero, as a
            ``Decimal``, ``str`` or ``int``.
    """

    open_lot_id: str
    quantity: Decimal | str | int


@dataclass(frozen=True, slots=True)
class TaxLotSale:
    """One checked tax-lot sell.

    Attributes:
        spec: The matching sell's order, its quantity the lots' exact total.
        lots: Each lot's trimmed ``open_lot_id`` and its checked quantity, in the caller's
            order.
    """

    spec: MarketSpec | LimitSpec
    lots: tuple[tuple[str, Decimal], ...]


def lot_label(i: int) -> str:
    """Name a lot entry as the caller indexes it.

    Args:
        i: The entry's index in ``lots``.

    Returns:
        ``lots[<i>]``.
    """
    return f"lots[{i}]"


def quantity_label(i: int) -> str:
    """Name a lot entry's quantity as the caller indexes it.

    Args:
        i: The entry's index in ``lots``.

    Returns:
        ``lots[<i>]["quantity"]``.
    """
    return f'lots[{i}]["quantity"]'


def check_lots(lots: object) -> list[tuple[str, Decimal]]:
    """Check the lot list's form, each entry in order, then that no id appears twice.

    Args:
        lots: The caller's ``lots``.

    Returns:
        Each entry's trimmed ``open_lot_id`` and its quantity checked greater than zero.

    Raises:
        TypeError: ``lots`` isn't a sequence, or is a ``str``, ``bytes`` or ``bytearray``; an
            entry isn't a mapping, an id isn't a ``str``, or a quantity is of a refused type.
        ValueError: ``lots`` is empty, an entry lacks a key or has another, an id is blank, a
            quantity isn't a finite number greater than zero, or a trimmed id appears twice.
    """
    # Text is a sequence too, of characters or ints, never of lots.
    if not isinstance(lots, Sequence) or isinstance(lots, str | bytes | bytearray):
        msg = f"lots must be a sequence of mappings, not {type(lots).__name__}"
        raise TypeError(msg)
    entries = cast("Sequence[object]", lots)
    if not entries:
        msg = "lots is empty: pass at least one lot"
        raise ValueError(msg)
    checked = [_check_entry(i, entry) for i, entry in enumerate(entries)]
    _check_unique([lot_id for lot_id, _ in checked])
    return checked


def _check_entry(i: int, entry: object) -> tuple[str, Decimal]:
    label = lot_label(i)
    if not isinstance(entry, Mapping):
        msg = f"{label} must be a mapping with {_KEYS_WORDS}, not {type(entry).__name__}"
        raise TypeError(msg)
    fields = cast("Mapping[object, object]", entry)
    problems = [f"missing {key!r}" for key in LOT_KEYS if key not in fields]
    problems += [f"unknown key {key!r}" for key in fields if key not in LOT_KEYS]
    if problems:
        msg = f"{label} must have exactly {_KEYS_WORDS}: " + "; ".join(problems)
        raise ValueError(msg)
    lot_id = fields["open_lot_id"]
    if not isinstance(lot_id, str):
        msg = f'{label}["open_lot_id"] must be a str, not {type(lot_id).__name__}'
        raise TypeError(msg)
    trimmed = lot_id.strip()
    if not trimmed:
        msg = f'{label}["open_lot_id"] is empty after trimming'
        raise ValueError(msg)
    return trimmed, check_positive(fields["quantity"], quantity_label(i))


def _check_unique(ids: list[str]) -> None:
    positions_by_id: dict[str, list[int]] = {}
    for i, lot_id in enumerate(ids):
        positions_by_id.setdefault(lot_id, []).append(i)
    for positions in positions_by_id.values():
        if len(positions) > 1:
            named = ", ".join(lot_label(i) for i in positions)
            msg = f"{named} have the same open_lot_id: each lot can appear once"
            raise ValueError(msg)


def exact_total(quantities: Sequence[Decimal]) -> Decimal:
    """Add checked quantities exactly, in a context built here, never the caller's.

    The precision covers every digit from the largest operand's first to the smallest
    exponent, plus room for the carries of the count, so with ``Inexact`` and ``Rounded``
    trapped no sum can round. ``Decimal`` addition keeps the smallest exponent, so the total
    is written with the most places a lot has (``2`` and ``3.000`` give ``5.000``).

    Args:
        quantities: Finite quantities, at least one.

    Returns:
        Their exact sum.
    """
    largest = max(quantity.adjusted() for quantity in quantities)
    smallest = min(finite_exponent(quantity, "a quantity") for quantity in quantities)
    precision = (largest - smallest + 1) + len(str(len(quantities)))
    context = exact_context(precision, [Inexact, Rounded, InvalidOperation, Overflow])
    return functools.reduce(context.add, quantities)


def tax_lot_sale(
    symbol: object,
    lots: object,
    *,
    limit_price: object,
    time_in_force: object,
    market_hours: object,
) -> TaxLotSale:
    """Check a tax-lot sell's arguments in the module's order and build its sale.

    Args:
        symbol: The caller's symbol.
        lots: The caller's lots.
        limit_price: The limit price, or ``None`` for a market sell.
        time_in_force: ``"gtc"`` or ``"gfd"``.
        market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

    Returns:
        The checked sale: the matching market or limit sell's spec for the lots' exact total,
        and the lots.

    Raises:
        TypeError: The symbol, the lot list's form, an id or a number is of a refused type, or
            a choice isn't a ``str``.
        ValueError: Any other refusal, the first in the module's order.
    """

    def numbers() -> Numbers[tuple[list[tuple[str, Decimal]], Decimal | None]]:
        checked_lots = check_lots(lots)
        checked_limit = None if limit_price is None else check_positive(limit_price, "limit_price")
        return Numbers(
            kind="market" if checked_limit is None else "limit",
            quantities=tuple(
                (quantity_label(i), quantity) for i, (_, quantity) in enumerate(checked_lots)
            ),
            prices={} if checked_limit is None else {"limit_price": checked_limit},
            values=(checked_lots, checked_limit),
        )

    checked = check_order(
        Asked(
            symbol=symbol,
            numbers=numbers,
            side="sell",
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
    )
    checked_lots, checked_limit = checked.numbers.values
    total = exact_total([quantity for _, quantity in checked_lots])
    spec = (
        MarketSpec(
            symbol=checked.symbol,
            side="sell",
            quantity=total,
            time_in_force=checked.time_in_force,
            market_hours=checked.market_hours,
        )
        if checked_limit is None
        else LimitSpec(
            symbol=checked.symbol,
            side="sell",
            quantity=total,
            limit_price=checked_limit,
            time_in_force=checked.time_in_force,
            market_hours=checked.market_hours,
        )
    )
    return TaxLotSale(spec=spec, lots=tuple(checked_lots))


def lot_fields(sale: TaxLotSale) -> dict[str, JSONValue]:
    """Give the fields a tax-lot sell adds to the matching sell's body.

    Args:
        sale: The checked sale.

    Returns:
        A new dict for each call. The fee fields copy what upstream robin_stocks'
        ``order_sell_tax_lot`` sends (https://github.com/jmfernandes/robin_stocks/pull/1648).
    """
    return {
        "tax_lot_selection_type": "custom",
        "tax_lots": [
            {"open_lot_id": lot_id, "quantity": plain_decimal(quantity)}
            for lot_id, quantity in sale.lots
        ],
        "position_effect": "close",
        "estimated_fees": [],
        "estimated_total_fee": "0.00",
    }
