"""The profitability finder: options whose chance of profit lies in a range, as ``Decimal``s.

The finder's keywords are typed by ``ProfitabilityKeywords`` and checked here, before
anything is sent: an unknown one raises ``TypeError`` as Python would, and the bounds go
through the numeric-input rule, since a ``float`` can't be compared exactly.
"""

import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypeAlias, TypedDict, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbols
from greenrobin_stocks._options._lookups import OptionType, check_filters, led_by
from greenrobin_stocks._options._quotes.finders import find_quoted
from greenrobin_stocks._options._quotes.models import NoTradableChain, OptionQuote, QuotedOption
from greenrobin_stocks._orders.choices import match_choice

TypeProfit: TypeAlias = Literal["chance_of_profit_short", "chance_of_profit_long"]


class ProfitabilityKeywords(TypedDict, total=False):
    """The keywords ``find_options_by_specific_profitability`` takes, each optional.

    A filter given as ``None`` is the same as one left out.

    Attributes:
        expiration_date: Only options expiring on this day, a ``datetime.date`` or a
            ``str`` written ``YYYY-MM-DD``.
        strike_price: Only options of this strike, a ``Decimal``, ``str`` or ``int`` greater
            than zero.
        option_type: Only ``"call"`` or only ``"put"`` options, in any case.
        type_profit: The chance compared, default ``"chance_of_profit_short"``; one of
            ``"chance_of_profit_short"`` and ``"chance_of_profit_long"``.
        profit_floor: The lowest chance kept, a fraction from 0 to 1 given as a ``Decimal``,
            ``str`` or ``int``; ``0`` by default.
        profit_ceiling: The highest chance kept, a fraction from 0 to 1 given as a
            ``Decimal``, ``str`` or ``int``; ``1`` by default.
    """

    expiration_date: str | datetime.date | None
    strike_price: Decimal | str | int | None
    option_type: OptionType | None
    type_profit: TypeProfit
    profit_floor: Decimal | str | int
    profit_ceiling: Decimal | str | int


_PROFIT_DEFAULTS: dict[str, object] = {
    "type_profit": "chance_of_profit_short",
    "profit_floor": 0,
    "profit_ceiling": 1,
}
# Robinhood's chances of profit are fractions, so a bound outside this range is a mistake,
# such as a percent, that would keep nothing or everything after every request was sent.
_LOWEST_CHANCE = Decimal(0)
_HIGHEST_CHANCE = Decimal(1)
_METHOD = "find_options_by_specific_profitability"
_KEYWORDS = ("expiration_date", "strike_price", "option_type", *_PROFIT_DEFAULTS)
_CHANCES: dict[str, Callable[[OptionQuote], Decimal | None]] = {
    "chance_of_profit_short": lambda quote: quote.chance_of_profit_short,
    "chance_of_profit_long": lambda quote: quote.chance_of_profit_long,
}


@dataclass(frozen=True)
class ProfitRule:
    """Which chance of profit a result is kept by, and its inclusive range.

    Attributes:
        chance: Reads the chance compared from a quote, ``chance_of_profit_short`` or
            ``chance_of_profit_long``.
        floor: The lowest chance kept.
        ceiling: The highest chance kept.
    """

    chance: Callable[[OptionQuote], Decimal | None]
    floor: Decimal
    ceiling: Decimal

    def keeps(self, result: QuotedOption) -> bool:
        """Say whether ``result``'s chance lies in the range; an absent one never does.

        An option with no quote has no chance of profit, so it is never kept.
        """
        value = None if result.quote is None else self.chance(result.quote)
        return value is not None and self.floor <= value <= self.ceiling


def check_profitability(keywords: Mapping[str, object]) -> ProfitRule:
    """Read the profit keywords, each default applying only when it is omitted.

    Args:
        keywords: The finder's keywords.

    Returns:
        The rule the results are kept by.

    Raises:
        ValueError: ``type_profit`` is a ``str`` other than its two values, a bound is a
            string that isn't a finite number, a bound isn't from 0 to 1, or the floor is
            above the ceiling.
        TypeError: ``type_profit`` isn't a ``str``, ``None`` included; or a bound of a type
            the numeric-input rule refuses, ``float``, ``bool`` and ``None`` included.
    """
    given = {**_PROFIT_DEFAULTS, **keywords}
    field = match_choice(given["type_profit"], "type_profit", tuple(_CHANCES))
    if field is None:
        # match_choice has refused anything but a str.
        shown = str.__repr__(cast("str", given["type_profit"]))
        msg = (
            f"type_profit must be 'chance_of_profit_short' or 'chance_of_profit_long', not {shown}"
        )
        raise ValueError(msg)
    floor = _check_bound(given["profit_floor"], "profit_floor")
    ceiling = _check_bound(given["profit_ceiling"], "profit_ceiling")
    # An empty range would read as "no option matches" after every request was sent.
    if floor > ceiling:
        msg = (
            f"profit_floor {plain_decimal(floor)} must not be above "
            f"profit_ceiling {plain_decimal(ceiling)}"
        )
        raise ValueError(msg)
    return ProfitRule(_CHANCES[field], floor, ceiling)


def _check_bound(value: object, name: str) -> Decimal:
    bound = check_number(value, name)
    if not _LOWEST_CHANCE <= bound <= _HIGHEST_CHANCE:
        msg = (
            f"{name} must be from {_LOWEST_CHANCE} to {_HIGHEST_CHANCE}, not {plain_decimal(bound)}"
        )
        raise ValueError(msg)
    return bound


def options_by_profitability(
    state: ClientState, input_symbols: object, keywords: Mapping[str, object]
) -> Routine[list[QuotedOption | UnknownSymbol | NoTradableChain]]:
    """Find each ticker's options whose chance of profit lies in the range asked.

    Raises what ``find_quoted`` raises, and the input errors below.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        keywords: The finder's keywords, as ``ProfitabilityKeywords`` lists them.

    Returns:
        As ``find_quoted`` returns them, keeping only the date, strike and type asked
        where given, and only the results whose chance lies in the range.

    Raises:
        TypeError: A keyword the finder doesn't take, or an argument of a type its rule
            refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
    """
    unknown = [name for name in keywords if name not in _KEYWORDS]
    if unknown:
        msg = f"{_METHOD}() got an unexpected keyword argument {unknown[0]!r}"
        raise TypeError(msg)
    with led_by(_METHOD):
        symbols = normalize_symbols(input_symbols)
        filters = check_filters(
            expiration_date=keywords.get("expiration_date"),
            strike_price=keywords.get("strike_price"),
            option_type=keywords.get("option_type"),
        )
        rule = check_profitability(keywords)
    return (yield from find_quoted(state, symbols, filters, keep=rule.keeps))
