"""The open-order window: the earliest update time an open-orders read asks for.

The open-order methods' docstrings say which orders the window leaves out, and why
cancel-all reads without it. As of 2026-11, Robinhood's glossary entry "Good-til-canceled
(GTC)" (https://robinhood.com/us/en/support/articles/360001215323/) gives a 90-day expiry for
good-til-canceled limit orders and none for stop-loss, stop-limit or trailing-stop orders. Its
Customer Agreement
(https://cdn.robinhood.com/assets/robinhood/legal/Robinhood-Customer-Agreement.pdf) states
the 90-day expiry too.
"""

import datetime
import math
from typing import Final

LOOKBACK_SECONDS: Final = 365 * 86_400 + 12 * 3_600


def window_start(now: float) -> str:
    """Return the start of the open-order window for a call made at ``now``.

    The window is the 365 calendar days before the call, counted in US Eastern Time, and may
    reach back up to one day further, never less. Eastern Time is four or five hours behind
    UTC, so a daylight-saving change between the two moments moves the Eastern day by one
    hour at most. The UTC instant 365 days and 12 hours before ``now`` is therefore no later
    than 365 and no earlier than 366 Eastern days back, on either side of a change.

    Example:
        >>> window_start(1_700_000_000.0)
        '2022-11-14T10:13:20Z'

    Args:
        now: The client clock's time, in seconds since the epoch; its fraction is dropped.

    Returns:
        That instant in UTC, written ``YYYY-MM-DDTHH:MM:SSZ``, the form Robinhood writes an
        order's ``updated_at`` in.
    """
    start = datetime.datetime.fromtimestamp(math.floor(now) - LOOKBACK_SECONDS, tz=datetime.UTC)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ")
