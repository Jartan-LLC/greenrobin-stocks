"""An option's price history: its rule, the path to its one request, and its bars.

The method's ``interval``, ``span`` and ``bounds`` are checked by the historicals check the
stock and app crypto historicals share, under the option rule below, before the option is
looked up.
"""

from typing import Final, Literal, TypeAlias, get_args

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    INTERVALS,
    HistoricalsRule,
    Interval,
    check_historicals_arguments,
    normalize_symbol,
)
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._options._lookups import check_contract, find_contract, led_by
from greenrobin_stocks._options._positions.models import (
    OptionHistoricalBar,
    OptionHistoricalSeries,
)
from greenrobin_stocks._options._positions.urls import OPTION_HISTORICALS
from greenrobin_stocks._request import IncompleteResponseError, request

Span: TypeAlias = Literal["day", "week", "year", "5year"]
Bounds: TypeAlias = Literal["extended", "regular", "trading"]

# The accepted values, in the order the ValueError lists them.
SPANS: Final[tuple[str, ...]] = get_args(Span)
BOUNDS: Final[tuple[str, ...]] = get_args(Bounds)

# The option historicals' rule, in the stock rule's wording. Read live, Robinhood answers
# "extended" for every span but refuses "trading" beyond a day.
HISTORICALS_RULE: Final = HistoricalsRule(
    intervals=INTERVALS,
    spans=SPANS,
    bounds=BOUNDS,
    refusal="{name} must be one of {listed}, not {value!r}",
    quoted=True,
    day_only="bounds={bounds!r} needs span='day', not span={span!r}",
    day_only_bounds=("trading",),
)


def history_bars(answer: object, symbol: str) -> list[OptionHistoricalBar]:
    """Read a history answer's bars, each carrying the symbol asked.

    Args:
        answer: The decoded history answer.
        symbol: The normalized symbol asked.

    Returns:
        One bar per data point, in Robinhood's order; ``[]`` when there is none.

    Raises:
        IncompleteResponseError: The answer has no ``data_points`` list.
        UnreadableFieldError: The answer isn't an object, or a data point can't be read.
    """
    series = build(OptionHistoricalSeries, answer)
    if series.data_points is None:
        raise IncompleteResponseError("data_points", subject=symbol)
    bars = list(series.data_points)
    for bar in bars:
        # Set through the model base's construction setter, for the reason stated where
        # _crypto/reads.py sets a crypto bar's symbol.
        set_at_construction(bar, symbol=symbol)
    return bars


def option_history(  # noqa: PLR0913 -- the contract, then the three historicals options
    state: ClientState,
    symbol: str,
    expiration_date: object,
    strike_price: object,
    option_type: str,
    *,
    interval: Interval,
    span: Span,
    bounds: Bounds,
) -> Routine[list[OptionHistoricalBar]]:
    """Read one option's price history: the check, the lookup, then one request.

    Args:
        state: The client's state.
        symbol: The ticker; trimmed and upper-cased before it is sent.
        expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
            ``YYYY-MM-DD``.
        strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
        option_type: ``"call"`` or ``"put"``.
        interval: The caller's ``interval``.
        span: The caller's ``span``.
        bounds: The caller's ``bounds``.

    Returns:
        The bars, each carrying the symbol asked.

    Raises:
        TypeError: As ``check_historicals_arguments`` or the lookup; nothing is sent.
        ValueError: As ``check_historicals_arguments`` under the option rule, or as the
            lookup; nothing is sent.
        UnknownSymbolError: As the lookup; no history is requested.
        NoTradableChainError: As the lookup; no history is requested.
        OptionNotFoundError: As the lookup; no history is requested.
        AmbiguousOptionError: As the lookup; no history is requested.
        UnexpectedResponseError: As the lookup.
        IncompleteResponseError: As the lookup; or the answer has no ``data_points`` list.
        UnreadableFieldError: As the lookup or ``history_bars``.
        RequestFailedError: A request failed.
    """
    with led_by("get_option_historicals"):
        check_historicals_arguments(interval, span, bounds, HISTORICALS_RULE)
        asked = normalize_symbol(symbol)
        contract = check_contract(expiration_date, strike_price, option_type)
    found = yield from find_contract(state, asked, contract)
    answer = yield from request(
        state,
        "GET",
        OPTION_HISTORICALS + found.id + "/",
        params={"interval": interval, "span": span, "bounds": bounds},
    )
    return history_bars(answer, asked)
