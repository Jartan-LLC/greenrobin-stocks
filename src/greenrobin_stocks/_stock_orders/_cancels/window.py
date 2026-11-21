"""The open-order window: the earliest update time an open-orders read asks for.

The open-orders read asks only for the orders updated in the last 365 days, counted in US
Eastern Time, and computes the bound without a time-zone database. Cancel-all reads without
it.

The bound keeps a read from paging through every order an account ever placed. Robinhood
documents that a good-til-canceled limit order expires 90 days after it is placed, in its
glossary entry "Good-til-canceled (GTC)"
(https://robinhood.com/us/en/support/articles/360001215323/) and in its Customer Agreement
(https://cdn.robinhood.com/assets/robinhood/legal/Robinhood-Customer-Agreement.pdf), so 365
days covers those several times over. It documents no expiry for good-til-canceled
stop-loss, stop-limit or trailing-stop orders: one last updated more than 365 days ago can
still be open, and falls outside the window. The open-orders read leaves it out, a gap in
what is reported. Cancel-all pays for the whole history instead: a caller uses it to be sure
nothing is left resting, so an order it missed would be a live order the caller believes is
gone.
"""

import datetime
import math
from typing import Final

# 365 days and 12 hours: the 12 hours keep any daylight-saving offset inside the one-day
# slack the window allows, so no time-zone database is needed.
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
