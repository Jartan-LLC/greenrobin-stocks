"""The open-order window: how far back the open-order reads look, from the client's clock."""

import datetime
import math
from typing import Final

# Ruling R-32: open orders and cancel-all read the orders of the last 365 days.
WINDOW_DAYS: Final = 365


def open_window_start(now: float) -> str:
    """Return the ``updated_at[gte]`` bound the open-order reads send.

    The bound is ``now``, rounded down to the second, less ``WINDOW_DAYS`` days and 12
    hours, written as a UTC timestamp. The window must reach at least ``WINDOW_DAYS``
    calendar days back in US Eastern Time and at most one day more. Eastern days are 24
    hours, give or take one across a daylight-saving change, so half a day further back
    keeps the bound inside both limits by at least 11 hours, with no time-zone database.

    Example:
        >>> open_window_start(1_700_000_000.0)
        '2022-11-14T10:13:20Z'

    Args:
        now: The client clock's now, in seconds since the epoch.

    Returns:
        The bound, as ``YYYY-MM-DDTHH:MM:SSZ``.
    """
    start = math.floor(now) - WINDOW_DAYS * 86_400 - 43_200
    return datetime.datetime.fromtimestamp(start, tz=datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
