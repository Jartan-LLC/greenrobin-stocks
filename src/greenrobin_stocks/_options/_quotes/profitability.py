"""The profitability finder: options whose chance of profit lies in a range, as ``Decimal``s.

It takes its options as keywords, so its signature meets the size rules with no
``noqa``. Every keyword is checked here, before anything is sent: an unknown
one raises ``TypeError`` as Python would, and the bounds go through the numeric-input
rule, since a ``float`` can't be compared exactly.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbols
from greenrobin_stocks._models.numeric_input import check_number
from greenrobin_stocks._options._lookups import check_filters
from greenrobin_stocks._options._quotes.finders import find_quoted
from greenrobin_stocks._options._quotes.models import OptionQuote, QuotedOption

_PROFIT_DEFAULTS: dict[str, object] = {
    "type_profit": "chance_of_profit_short",
    "profit_floor": 0,
    "profit_ceiling": 1,
}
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
    given = {**_PROFIT_DEFAULTS, **options}
    field = given["type_profit"]
    if not isinstance(field, str) or field not in _CHANCES:
        msg = "type_profit must be 'chance_of_profit_short' or 'chance_of_profit_long'"
        raise ValueError(msg)
    floor = check_number(given["profit_floor"], "profit_floor")
    ceiling = check_number(given["profit_ceiling"], "profit_ceiling")
    # An empty range would read as "no option matches" after every request was sent.
    if floor > ceiling:
        msg = f"profit_floor must not be above profit_ceiling, got {floor} and {ceiling}"
        raise ValueError(msg)
    return ProfitRule(_CHANCES[field], floor, ceiling)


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
        As ``find_quoted`` returns them, keeping only the date, strike and type asked
        where given, and only the results whose chance lies in the range.

    Raises:
        TypeError: A keyword the finder doesn't take, or an argument of a type its rule
            refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        NoTradableChainError: As ``find_quoted`` raises it.
        UnexpectedResponseError: As ``find_quoted`` raises it.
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
            keep=rule.keeps,
        )
    )
