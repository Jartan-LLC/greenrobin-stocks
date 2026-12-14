"""The historicals options and the one check of them, made before anything is sent.

The ``Literal`` aliases are module-level names, so a method annotation that names one
resolves at run time. ``check_historicals_arguments`` serves both the stock historicals and
app crypto's: each area passes a ``HistoricalsRule`` holding its own accepted values and
refusal wording.
"""

from dataclasses import dataclass
from typing import Literal, TypeAlias, get_args

Interval: TypeAlias = Literal["5minute", "10minute", "hour", "day", "week"]
Span: TypeAlias = Literal["day", "week", "month", "3month", "year", "5year"]
Bounds: TypeAlias = Literal["regular", "extended", "trading"]

INTERVALS: tuple[str, ...] = get_args(Interval)
SPANS: tuple[str, ...] = get_args(Span)
BOUNDS: tuple[str, ...] = get_args(Bounds)

# The bounds that reach outside regular hours, which Robinhood answers for one day only.
_DAY_ONLY_BOUNDS = ("extended", "trading")


@dataclass(frozen=True)
class HistoricalsRule:
    """One area's historicals options: the values each accepts and the refusal wording.

    Attributes:
        intervals: The accepted ``interval`` values, in the order the refusal lists them.
        spans: The accepted ``span`` values, likewise.
        bounds: The accepted ``bounds`` values, likewise.
        refusal: The message for a value outside its list, formatted with ``name``,
            ``listed`` and ``value``.
        quoted: Whether ``listed`` gives each accepted value as its ``repr``, not bare.
        day_only: The message for day-only bounds with another span, formatted with
            ``bounds`` and ``span``.
    """

    intervals: tuple[str, ...]
    spans: tuple[str, ...]
    bounds: tuple[str, ...]
    refusal: str
    quoted: bool
    day_only: str


# The stock historicals' rule.
HISTORICALS_RULE = HistoricalsRule(
    intervals=INTERVALS,
    spans=SPANS,
    bounds=BOUNDS,
    refusal="{name} must be one of {listed}, not {value!r}",
    quoted=True,
    day_only="bounds={bounds!r} needs span='day', not span={span!r}",
)


def _check_one(name: str, value: object, accepted: tuple[str, ...], rule: HistoricalsRule) -> None:
    if isinstance(value, str) and value in accepted:
        return
    listed = ", ".join(repr(option) if rule.quoted else option for option in accepted)
    raise ValueError(rule.refusal.format(name=name, listed=listed, value=value))


def check_historicals_arguments(
    interval: object, span: object, bounds: object, rule: HistoricalsRule
) -> None:
    """Check the historicals options, as given: no trimming, no case folding.

    ``interval`` is checked first, then ``span``, then ``bounds``.

    Args:
        interval: The caller's ``interval``.
        span: The caller's ``span``.
        bounds: The caller's ``bounds``.
        rule: The calling area's accepted values and wording.

    Raises:
        ValueError: A value isn't one its option accepts, a non-``str`` included, in
            ``rule.refusal``'s wording; or ``bounds`` is ``"extended"`` or ``"trading"`` with
            a ``span`` other than ``"day"``, in ``rule.day_only``'s.
    """
    _check_one("interval", interval, rule.intervals, rule)
    _check_one("span", span, rule.spans, rule)
    _check_one("bounds", bounds, rule.bounds, rule)
    if bounds in _DAY_ONLY_BOUNDS and span != "day":
        raise ValueError(rule.day_only.format(bounds=bounds, span=span))
