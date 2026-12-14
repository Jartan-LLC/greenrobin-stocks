"""An option's price history: its keywords, the path to its one request, and its bars.

The method's keywords are typed by ``OptionHistoricalsKeywords`` and checked here, before
the option is looked up: an unknown one raises ``TypeError`` as Python would, and a value
outside its list raises ``ValueError``.
"""

from collections.abc import Mapping
from typing import Final, Literal, TypeAlias, TypedDict, Unpack, cast, get_args

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._options._lookups import check_contract, find_contract
from greenrobin_stocks._options._positions.models import (
    OptionHistoricalBar,
    OptionHistoricalSeries,
)
from greenrobin_stocks._options._positions.urls import OPTION_HISTORICALS
from greenrobin_stocks._request import IncompleteResponseError, request

Interval: TypeAlias = Literal["5minute", "10minute", "hour", "day", "week"]
Span: TypeAlias = Literal["day", "week", "year", "5year"]
Bounds: TypeAlias = Literal["extended", "regular", "trading"]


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

    interval: Interval
    span: Span
    bounds: Bounds


# The accepted values, in the order the ValueError lists them.
INTERVALS: Final[tuple[str, ...]] = get_args(Interval)
SPANS: Final[tuple[str, ...]] = get_args(Span)
BOUNDS: Final[tuple[str, ...]] = get_args(Bounds)
_ACCEPTED = {"interval": INTERVALS, "span": SPANS, "bounds": BOUNDS}
_DEFAULTS = {"interval": "hour", "span": "week", "bounds": "regular"}


def check_history_options(keywords: Mapping[str, object]) -> tuple[str, str, str]:
    """Read the historicals keywords, each default applying only when it is omitted.

    Args:
        keywords: The method's keywords.

    Returns:
        ``interval``, ``span`` and ``bounds``, each as given or its default.

    Raises:
        TypeError: A keyword other than ``interval``, ``span`` or ``bounds``, the first in
            the call's order.
        ValueError: A value outside its list, ``interval`` checked first, then ``span``,
            then ``bounds``; the message names the argument, the value and the values
            accepted.
    """
    for key in keywords:
        if key not in _ACCEPTED:
            msg = f"get_option_historicals() got an unexpected keyword argument {key!r}"
            raise TypeError(msg)
    return (
        _checked(keywords, "interval"),
        _checked(keywords, "span"),
        _checked(keywords, "bounds"),
    )


def _checked(keywords: Mapping[str, object], name: str) -> str:
    """The value of keyword ``name``, or its default, refused when outside its list."""
    value = keywords.get(name, _DEFAULTS[name])
    accepted = _ACCEPTED[name]
    if not isinstance(value, str) or value not in accepted:
        listed = ", ".join(repr(item) for item in accepted)
        msg = f"{name} must be one of {listed}, not {value!r}"
        raise ValueError(msg)
    return value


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


def option_history(
    state: ClientState,
    symbol: str,
    expiration_date: object,
    strike_price: object,
    option_type: str,
    **keywords: Unpack[OptionHistoricalsKeywords],
) -> Routine[list[OptionHistoricalBar]]:
    """Read one option's price history: the keywords, the lookup, then one request.

    Args:
        state: The client's state.
        symbol: The ticker; trimmed and upper-cased before it is sent.
        expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
            ``YYYY-MM-DD``.
        strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
        option_type: ``"call"`` or ``"put"``.
        **keywords: ``interval``, ``span`` and ``bounds``, as ``OptionHistoricalsKeywords``.

    Returns:
        The bars, each carrying the symbol asked.

    Raises:
        TypeError: As ``check_history_options`` or the lookup raises it; nothing is sent.
        ValueError: As ``check_history_options`` or the lookup raises it; nothing is sent.
        UnknownSymbolError: As the lookup raises it; no history is requested.
        NoTradableChainError: As the lookup raises it; no history is requested.
        OptionNotFoundError: As the lookup raises it; no history is requested.
        AmbiguousOptionError: As the lookup raises it; no history is requested.
        UnexpectedResponseError: As the lookup raises it.
        IncompleteResponseError: As the lookup raises it, or the answer has no
            ``data_points`` list.
        UnreadableFieldError: As the lookup or ``history_bars`` raises it.
        RequestFailedError: A request failed.
    """
    interval, span, bounds = check_history_options(keywords)
    asked = normalize_symbol(symbol)
    contract = check_contract(expiration_date, strike_price, option_type)
    option = yield from find_contract(state, asked, contract)
    # find_contract returns only an option that has its id.
    option_id = cast("str", option.id)
    answer = yield from request(
        state,
        "GET",
        OPTION_HISTORICALS + option_id + "/",
        params={"interval": interval, "span": span, "bounds": bounds},
    )
    return history_bars(answer, asked)
