"""The final gate's transfer day: which records count as the run's day, and its internal limit.

The confirmation screen's transfers line (``confirmation.py``) and the run's daily stop
(``run.py``) both count from here, so the two never disagree on what today holds.
"""

import datetime
from collections.abc import Iterable, Iterator
from typing import Final, NamedTuple

from greenrobin_stocks import UnifiedTransfer

INTERNAL: Final = "internal"
"""The ``transfer_type`` of a transfer between the login's own accounts."""
INTERNAL_TRANSFERS_A_DAY: Final = 10
"""The internal transfers Robinhood lets a login make in a day: the figure Robinhood's help
article gives, as the library's ``Client.transfer_funds_between_accounts`` docstring cites it.
The library doesn't check it, so the run's daily stop does."""

_NEW_YORK_STANDARD: Final = datetime.timedelta(hours=5)
_DAY_START: Final = datetime.time(4, tzinfo=datetime.UTC)
_DAY_LENGTH: Final = datetime.timedelta(hours=25)


class DayWindow(NamedTuple):
    """The run's day, in UTC: from ``start``, inclusive, to ``end``, exclusive."""

    start: datetime.datetime
    end: datetime.datetime


def day_window(now: float) -> DayWindow:
    """Give the run's day: 25 hours from 04:00Z on the run's date at a fixed UTC-5.

    It covers the New York day under EST and EDT alike with no time-zone database, so it never
    misses a record of that day; it takes in up to an hour more, or the whole previous New York
    day for a run between 00:00 and 01:00 EDT.

    Args:
        now: The run's clock, in seconds since the epoch.

    Returns:
        The window.
    """
    moment = datetime.datetime.fromtimestamp(now, datetime.UTC) - _NEW_YORK_STANDARD
    start = datetime.datetime.combine(moment.date(), _DAY_START)
    return DayWindow(start, start + _DAY_LENGTH)


def in_window(created: object, window: DayWindow) -> bool:
    """Tell whether a record's ``created_at`` falls in the run's day.

    Args:
        created: The record's ``created_at`` as sent.
        window: The run's day, from :func:`day_window`.

    Returns:
        Whether the time is inside the window, a time with no zone read as UTC; ``True``
        for an absent or unreadable time, so a record that may be today's counts.
    """
    try:
        moment = datetime.datetime.fromisoformat(str(created))
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.UTC)
    return window.start <= moment < window.end


def internal_in(records: Iterable[UnifiedTransfer], window: DayWindow) -> Iterator[UnifiedTransfer]:
    """Give the internal transfer records of the run's day, in their order.

    Args:
        records: The login's transfer history records.
        window: The run's day, from :func:`day_window`.

    Returns:
        Each record that is ``internal`` and falls in the window.
    """
    for record in records:
        if record.transfer_type == INTERNAL and in_window(record.raw.get("created_at"), window):
            yield record


def internal_today(records: Iterable[UnifiedTransfer], window: DayWindow) -> int:
    """Count the internal transfers made in the run's day, whatever their amount or direction.

    Args:
        records: The login's transfer history records.
        window: The run's day, from :func:`day_window`.

    Returns:
        How many records are ``internal`` and fall in the window.
    """
    return sum(1 for _ in internal_in(records, window))
