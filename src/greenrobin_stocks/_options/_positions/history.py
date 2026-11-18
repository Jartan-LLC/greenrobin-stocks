"""An option's price history: its keywords, the path to its one request, and its bars.

The method takes its three options as keywords through ``OptionHistoricalsKeywords``, so
its signature meets the size rules with no ``noqa`` (#19). Every keyword is checked here,
before the option is looked up: an unknown one raises ``TypeError`` as Python would, and
a value outside 3.4.16's lists raises ``ValueError`` instead of logging and returning
``[None]``.
"""

from collections.abc import Mapping
from typing import TypedDict, Unpack

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError, normalize_symbol
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups import option_for_contract
from greenrobin_stocks._options._positions.models import (
    OptionHistoricalBar,
    OptionHistoricalSeries,
)
from greenrobin_stocks._options._positions.urls import OPTION_HISTORICALS
from greenrobin_stocks._request import request


class OptionHistoricalsKeywords(TypedDict, total=False):
    """The keywords ``get_option_historicals`` takes, each optional.

    Each value is compared exactly, so ``"Hour"`` is refused like any other value outside
    its list.

    Attributes:
        interval: The width of each bar, default ``"hour"``; one of ``"5minute"``,
            ``"10minute"``, ``"hour"``, ``"day"`` and ``"week"``.
        span: How far back the bars go, default ``"week"``; one of ``"day"``, ``"week"``,
            ``"year"`` and ``"5year"``.
        bounds: The trading hours covered, default ``"regular"``; one of ``"extended"``,
            ``"regular"`` and ``"trading"``.
    """

    interval: str
    span: str
    bounds: str


# 3.4.16's lists, in its order. Tuples, so an unhashable value is refused like any other.
INTERVALS = ("5minute", "10minute", "hour", "day", "week")
SPANS = ("day", "week", "year", "5year")
BOUNDS = ("extended", "regular", "trading")
_ACCEPTED = {"interval": INTERVALS, "span": SPANS, "bounds": BOUNDS}
_DEFAULTS = {"interval": "hour", "span": "week", "bounds": "regular"}


def check_history_options(options: Mapping[str, object]) -> tuple[str, str, str]:
    """Read the historicals keywords, each default applying only when it is omitted.

    Args:
        options: The method's keywords.

    Returns:
        ``interval``, ``span`` and ``bounds``, each as given or its default.

    Raises:
        TypeError: A keyword other than the three, the first in the call's order.
        ValueError: A value outside its list, ``interval`` checked first, then ``span``,
            then ``bounds``; the message names the argument, the value and the values
            accepted.
    """
    for key in options:
        if key not in _ACCEPTED:
            msg = f"get_option_historicals() got an unexpected keyword argument {key!r}"
            raise TypeError(msg)
    checked: list[str] = []
    for name, accepted in _ACCEPTED.items():
        value = options.get(name, _DEFAULTS[name])
        if not isinstance(value, str) or value not in accepted:
            listed = ", ".join(repr(item) for item in accepted)
            msg = f"{name} must be one of {listed}, not {value!r}"
            raise ValueError(msg)
        checked.append(value)
    interval, span, bounds = checked
    return interval, span, bounds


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
        # A bar's .raw stays the data point as received, so the symbol is set past the
        # model's freeze. Ceiling: one declared field of one model; once the model base can
        # supply a field from outside the payload, this moves to it.
        object.__setattr__(bar, "symbol", symbol)
    return bars


def option_history(
    state: ClientState,
    symbol: str,
    expiration_date: str,
    strike_price: object,
    option_type: str,
    **options: Unpack[OptionHistoricalsKeywords],
) -> Routine[list[OptionHistoricalBar]]:
    """Read one option's price history: the keywords, the lookup, then one request.

    Args:
        state: The client's state.
        symbol: The stock symbol; trimmed and upper-cased before it is sent.
        expiration_date: The ``YYYY-MM-DD`` expiration date.
        strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
        option_type: ``"call"`` or ``"put"``.
        **options: ``interval``, ``span`` and ``bounds``, as ``OptionHistoricalsKeywords``.

    Returns:
        The bars, each carrying the symbol asked.

    Raises:
        TypeError: As ``check_history_options`` or the lookup raises it; nothing is sent.
        ValueError: As ``check_history_options`` or the lookup raises it; nothing is sent.
        UnknownSymbolError: As the lookup raises it; no history is requested.
        NoTradableChainError: As the lookup raises it; no history is requested.
        OptionNotFoundError: As the lookup raises it; no history is requested.
        AmbiguousOptionError: As the lookup raises it; no history is requested.
        IncompleteResponseError: The option found has no ``id``, or the answer has no
            ``data_points`` list.
        UnreadableFieldError: As ``history_bars`` raises it.
        RequestFailedError: A request failed.
    """
    interval, span, bounds = check_history_options(options)
    option = yield from option_for_contract(
        state, symbol, expiration_date, strike_price, option_type
    )
    # The lookup checked the symbol by this same rule, so this can't raise.
    asked = normalize_symbol(symbol)
    if option.id is None:
        raise IncompleteResponseError("id", subject=asked)
    answer = yield from request(
        state,
        "GET",
        OPTION_HISTORICALS + option.id + "/",
        params={"interval": interval, "span": span, "bounds": bounds},
    )
    return history_bars(answer, asked)
