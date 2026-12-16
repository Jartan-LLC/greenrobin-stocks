"""The open-order window: how far back the open-order reads look, from the client's clock.

The stock and option open-order reads both send :func:`open_window_start`'s bound. Their
docstrings say which orders the window leaves out, and why cancel-all reads without it.
"""

import datetime
import math
from typing import Final

# Both open-order reads use this window. It is sized on the option good-til-canceled lifetime,
# which ``get_all_open_option_orders`` states from Robinhood's "Placing an options trade" support
# article (https://robinhood.com/us/en/support/articles/placing-an-options-trade/), and is longer
# than that lifetime because the errors are unequal: one too short can leave a resting order
# unlisted, one too long only costs pages of history. A stock stop order has no expiry, so it can
# rest past any window, as ``get_all_open_stock_orders`` states; cancel-all reads the whole
# history for that reason.
WINDOW_DAYS: Final = 365


def open_window_start(now: float) -> str:
    """Return the ``updated_at[gte]`` bound the open-order reads send.

    The extra 12 hours keep the window between ``WINDOW_DAYS`` and ``WINDOW_DAYS`` + 1
    calendar days in US Eastern Time across a daylight-saving change, with no time-zone
    database: Eastern Time is four or five hours behind UTC, so a change moves the Eastern day
    by an hour at most.

    Example:
        >>> open_window_start(1_700_000_000.0)
        '2022-11-14T10:13:20Z'

    Args:
        now: The client clock's now, in seconds since the epoch; its fraction is dropped.

    Returns:
        The bound in UTC, as ``YYYY-MM-DDTHH:MM:SSZ``, the form Robinhood writes an order's
        ``updated_at`` in.
    """
    start = math.floor(now) - WINDOW_DAYS * 86_400 - 43_200
    return datetime.datetime.fromtimestamp(start, tz=datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
