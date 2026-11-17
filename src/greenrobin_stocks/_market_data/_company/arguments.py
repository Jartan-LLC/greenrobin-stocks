"""The historicals options and their check, made before anything is sent.

The ``Literal`` aliases are module-level names, so a method annotation that names one
resolves at run time.
"""

from typing import Literal, TypeAlias, get_args

Interval: TypeAlias = Literal["5minute", "10minute", "hour", "day", "week"]
Span: TypeAlias = Literal["day", "week", "month", "3month", "year", "5year"]
Bounds: TypeAlias = Literal["regular", "extended", "trading"]

INTERVALS: tuple[str, ...] = get_args(Interval)
SPANS: tuple[str, ...] = get_args(Span)
BOUNDS: tuple[str, ...] = get_args(Bounds)

# The bounds that reach outside regular hours, which Robinhood answers for one day only.
_DAY_ONLY_BOUNDS = ("extended", "trading")


def _check_one(name: str, value: object, accepted: tuple[str, ...]) -> None:
    if isinstance(value, str) and value in accepted:
        return
    listed = ", ".join(repr(option) for option in accepted)
    msg = f"{name} must be one of {listed}, not {value!r}"
    raise ValueError(msg)


def check_historicals_arguments(interval: object, span: object, bounds: object) -> None:
    """Check the historicals options, as given: no trimming, no case folding.

    Args:
        interval: The caller's ``interval``.
        span: The caller's ``span``.
        bounds: The caller's ``bounds``.

    Raises:
        ValueError: A value isn't one its option accepts, naming the option, the value and
            the values accepted; or ``bounds`` is ``"extended"`` or ``"trading"`` with a
            ``span`` other than ``"day"``.
    """
    _check_one("interval", interval, INTERVALS)
    _check_one("span", span, SPANS)
    _check_one("bounds", bounds, BOUNDS)
    if bounds in _DAY_ONLY_BOUNDS and span != "day":
        msg = f"bounds={bounds!r} needs span='day', not span={span!r}"
        raise ValueError(msg)
