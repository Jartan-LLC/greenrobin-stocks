"""The historicals options and the one check of them, made before anything is sent.

The ``Literal`` aliases are module-level names, so a method annotation that names one
resolves at run time. ``check_historicals_arguments`` serves the stock, app crypto and option
historicals: each area passes a ``HistoricalsRule`` holding its own accepted values, refusal
wording and the bounds it answers for one day only.
"""

from dataclasses import dataclass
from typing import Literal, TypeAlias, get_args

from greenrobin_stocks._orders.choices import match_choice

Interval: TypeAlias = Literal["5minute", "10minute", "hour", "day", "week"]
Span: TypeAlias = Literal["day", "week", "month", "3month", "year", "5year"]
Bounds: TypeAlias = Literal["regular", "extended", "trading"]

INTERVALS: tuple[str, ...] = get_args(Interval)
SPANS: tuple[str, ...] = get_args(Span)
BOUNDS: tuple[str, ...] = get_args(Bounds)


@dataclass(frozen=True)
class HistoricalsRule:
    """One area's historicals options: the values each accepts and the refusal wording.

    It also holds the bounds Robinhood answers for one day only, which differ by area.

    Attributes:
        intervals: The accepted ``interval`` values, in the order the refusal lists them.
        spans: The accepted ``span`` values, likewise.
        bounds: The accepted ``bounds`` values, likewise.
        refusal: The message for a value outside its list, formatted with ``name``,
            ``listed`` and ``value``.
        quoted: Whether ``listed`` gives each accepted value as its ``repr``, not bare.
        day_only: The message for day-only bounds with another span, formatted with
            ``bounds`` and ``span``.
        day_only_bounds: The ``bounds`` values that need ``span="day"``.
    """

    intervals: tuple[str, ...]
    spans: tuple[str, ...]
    bounds: tuple[str, ...]
    refusal: str
    quoted: bool
    day_only: str
    day_only_bounds: tuple[str, ...]


# The stock historicals' rule: the bounds reaching outside regular hours are answered for one
# day only.
HISTORICALS_RULE = HistoricalsRule(
    intervals=INTERVALS,
    spans=SPANS,
    bounds=BOUNDS,
    refusal="{name} must be one of {listed}, not {value!r}",
    quoted=True,
    day_only="bounds={bounds!r} needs span='day', not span={span!r}",
    day_only_bounds=("extended", "trading"),
)


def _check_one(name: str, value: object, accepted: tuple[str, ...], rule: HistoricalsRule) -> str:
    member = match_choice(value, name, accepted)
    if member is not None:
        return member
    listed = ", ".join(repr(option) if rule.quoted else option for option in accepted)
    raise ValueError(rule.refusal.format(name=name, listed=listed, value=value))


def check_historicals_arguments(
    interval: object, span: object, bounds: object, rule: HistoricalsRule
) -> None:
    """Check the historicals options, as given: no trimming, no case folding.

    ``interval`` is checked first, then ``span``, then ``bounds``, each for its type and then
    its value, then the day-only bounds.

    Args:
        interval: The caller's ``interval``.
        span: The caller's ``span``.
        bounds: The caller's ``bounds``.
        rule: The calling area's accepted values and wording.

    Raises:
        TypeError: A value isn't a ``str``; the message names the argument and the type.
        ValueError: A ``str`` isn't one its option accepts, in ``rule.refusal``'s wording; or
            ``bounds`` is one of ``rule.day_only_bounds`` with a ``span`` other than
            ``"day"``, in ``rule.day_only``'s.
    """
    _check_one("interval", interval, rule.intervals, rule)
    checked_span = _check_one("span", span, rule.spans, rule)
    checked_bounds = _check_one("bounds", bounds, rule.bounds, rule)
    if checked_bounds in rule.day_only_bounds and checked_span != "day":
        raise ValueError(rule.day_only.format(bounds=bounds, span=span))
