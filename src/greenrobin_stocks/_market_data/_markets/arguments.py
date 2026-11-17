"""The markets' argument rules, checked before anything is sent.

Each refusal names the argument; ``date`` and ``direction`` refusals also give the value as
passed and the form or values accepted.
"""

import datetime
import re

_MARKET = re.compile("[A-Za-z0-9]+")
_DATE = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DIRECTIONS = ("up", "down")


def _require_str(value: object, argument: str) -> str:
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    return value


def checked_market(value: object) -> str:
    """Check a market's MIC; it goes into a URL path, so only letters and digits pass.

    Args:
        value: The caller's ``market``.

    Returns:
        The MIC trimmed and upper-cased, the form sent and matched.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty after trimming, or holds anything but ASCII letters
            and digits.
    """
    market = _require_str(value, "market").strip()
    if not market:
        msg = "market is empty after trimming"
        raise ValueError(msg)
    if not _MARKET.fullmatch(market):
        msg = "market must hold only letters and digits"
        raise ValueError(msg)
    return market.upper()


def checked_date(value: object) -> str:
    """Check that a date is a real calendar date written ``YYYY-MM-DD``.

    The form is matched here rather than by ``datetime.date.fromisoformat``, which also
    accepts forms such as ``20260102``.

    Args:
        value: The caller's ``date``.

    Returns:
        The date as given.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't written ``YYYY-MM-DD``, or names no calendar day.
    """
    date = _require_str(value, "date")
    if not (_DATE.fullmatch(date) and _is_calendar_day(date)):
        msg = f"date must be a calendar date written YYYY-MM-DD, not {date!r}"
        raise ValueError(msg)
    return date


def _is_calendar_day(date: str) -> bool:
    year, month, day = (int(part) for part in date.split("-"))
    try:
        datetime.date(year, month, day)
    except ValueError:
        # The refusal is raised by the caller, after this handler, so nothing is chained.
        return False
    return True


def checked_direction(value: object) -> str:
    """Check a movers direction.

    Args:
        value: The caller's ``direction``.

    Returns:
        ``"up"`` or ``"down"``: the direction trimmed and lower-cased, the form sent.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't ``up`` or ``down`` after trimming, in any case.
    """
    direction = _require_str(value, "direction")
    normalized = direction.strip().lower()
    if normalized not in _DIRECTIONS:
        msg = f"direction must be 'up' or 'down', not {direction!r}"
        raise ValueError(msg)
    return normalized
