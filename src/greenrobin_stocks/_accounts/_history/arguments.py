"""The portfolio history's ``interval``, ``span`` and ``bounds``: their values and their check.

Each set is defined once, as a ``Literal``, and shared by the methods' annotations, the
check below and the methods' docstring.
"""

from typing import Final, Literal, get_args

Interval = Literal["5minute", "10minute", "hour", "day", "week"]
Span = Literal["day", "week", "month", "3month", "year", "5year", "all"]
Bounds = Literal["regular", "extended", "trading"]

INTERVALS: Final[tuple[str, ...]] = get_args(Interval)
SPANS: Final[tuple[str, ...]] = get_args(Span)
BOUNDS: Final[tuple[str, ...]] = get_args(Bounds)
# The bounds Robinhood serves only for a day's span.
DAY_ONLY_BOUNDS: Final[tuple[str, ...]] = ("extended", "trading")


def check_history_arguments(interval: object, span: object, bounds: object) -> dict[str, str]:
    """Refuse an ``interval``, ``span`` or ``bounds`` outside its list, in that order.

    Membership is exact: no trimming and no case folding, and a value that isn't a
    ``str``, ``None`` included, is in no list. The first failure raises.

    Args:
        interval: The caller's ``interval``.
        span: The caller's ``span``.
        bounds: The caller's ``bounds``.

    Returns:
        The three values by parameter name, as given: the history request's query.

    Raises:
        ValueError: A value outside its list, or ``extended`` or ``trading`` bounds with
            a span other than ``day``.
    """
    checked: dict[str, str] = {}
    for name, value, accepted in (
        ("interval", interval, INTERVALS),
        ("span", span, SPANS),
        ("bounds", bounds, BOUNDS),
    ):
        if not isinstance(value, str) or value not in accepted:
            listed = ", ".join(repr(item) for item in accepted)
            msg = f"{name} must be one of {listed}, not {value!r}"
            raise ValueError(msg)
        checked[name] = value
    if bounds in DAY_ONLY_BOUNDS and span != "day":
        msg = f"bounds={bounds!r} needs span='day', not span={span!r}"
        raise ValueError(msg)
    return checked
