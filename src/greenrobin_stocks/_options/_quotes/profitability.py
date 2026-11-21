"""The profitability finder: options whose chance of profit lies in a range, as ``Decimal``s.

It takes its options as keywords, as 3.4.16 did, so its signature meets the size rules
with no ``noqa`` (#19). Every keyword is checked here, before anything is sent: an unknown
one raises ``TypeError`` as Python would, and the bounds go through the numeric-input
rule, since a ``float`` can't be compared exactly.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbols
from greenrobin_stocks._models.numeric_input import check_number
from greenrobin_stocks._options._lookups import check_filters
from greenrobin_stocks._options._quotes.finders import find_quoted
from greenrobin_stocks._options._quotes.models import QuotedOption

_KEYWORDS = (
    "expiration_date",
    "strike_price",
    "option_type",
    "type_profit",
    "profit_floor",
    "profit_ceiling",
)
_PROFIT_FIELDS = ("chance_of_profit_short", "chance_of_profit_long")


@dataclass(frozen=True)
class ProfitRule:
    """Which chance of profit a result is kept by, and its inclusive range.

    Attributes:
        field: ``"chance_of_profit_short"`` or ``"chance_of_profit_long"``.
        floor: The lowest chance kept.
        ceiling: The highest chance kept.
    """

    field: str
    floor: Decimal
    ceiling: Decimal

    def keeps(self, result: QuotedOption) -> bool:
        """Say whether ``result``'s chance lies in the range; an absent one never does."""
        value = cast("Decimal | None", getattr(result.quote, self.field))
        return value is not None and self.floor <= value <= self.ceiling


def check_profitability(options: Mapping[str, object]) -> ProfitRule:
    """Read the profit keywords, each default applying only when it is omitted.

    Args:
        options: The finder's keywords.

    Returns:
        The rule the results are kept by.

    Raises:
        ValueError: ``type_profit`` is neither of its two values, a bound is a string that
            isn't a finite number, or the floor is above the ceiling.
        TypeError: A bound of a type the numeric-input rule refuses, ``float``, ``bool``
            and ``None`` included.
    """
    field = options.get("type_profit", "chance_of_profit_short")
    if field not in _PROFIT_FIELDS:
        msg = "type_profit must be 'chance_of_profit_short' or 'chance_of_profit_long'"
        raise ValueError(msg)
    floor = check_number(options.get("profit_floor", 0), "profit_floor")
    ceiling = check_number(options.get("profit_ceiling", 1), "profit_ceiling")
    # An empty range would read as "no option matches" after every request was sent.
    if floor > ceiling:
        msg = f"profit_floor must not be above profit_ceiling, got {floor} and {ceiling}"
        raise ValueError(msg)
    return ProfitRule(cast("str", field), floor, ceiling)


def options_by_profitability(
    state: ClientState, input_symbols: object, options: Mapping[str, object]
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options whose chance of profit lies in the range asked.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        options: The finder's keywords: ``expiration_date``, ``strike_price``,
            ``option_type``, ``type_profit``, ``profit_floor`` and ``profit_ceiling``.

    Returns:
        As ``find_quoted`` returns them, keeping only the date asked when one is given,
        and only the results whose chance lies in the range.

    Raises:
        TypeError: A keyword the finder doesn't take, or an argument of a type its rule
            refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        NoTradableChainError: As ``find_quoted`` raises it.
        IncompleteResponseError: As ``find_quoted`` raises it.
        OptionNotFoundError: As ``find_quoted`` raises it.
        UnreadableFieldError: As ``find_quoted`` raises it.
        RequestFailedError: As ``find_quoted`` raises it.
    """
    unknown = [name for name in options if name not in _KEYWORDS]
    if unknown:
        msg = (
            "find_options_by_specific_profitability() got an unexpected keyword argument "
            f"{unknown[0]!r}"
        )
        raise TypeError(msg)
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        expiration_date=options.get("expiration_date"),
        strike_price=options.get("strike_price"),
        option_type=options.get("option_type"),
    )
    rule = check_profitability(options)
    return (
        yield from find_quoted(
            state,
            symbols,
            filters,
            same_expiration=filters.expiration_date is not None,
            keep=rule.keeps,
        )
    )
