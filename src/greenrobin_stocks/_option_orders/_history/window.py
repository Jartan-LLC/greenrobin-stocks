"""The open-order window: how far back the open-order read looks, from the client's clock."""

import datetime
import math
from typing import Final

# ``get_all_open_option_orders`` states the good-til-canceled lifetime from Robinhood's "Placing
# an options trade" support article
# (https://robinhood.com/us/en/support/articles/placing-an-options-trade/). The window is longer
# than that lifetime because the errors are unequal: one too short can leave a resting order
# unlisted, one too long only costs pages of history.
WINDOW_DAYS: Final = 365


def open_window_start(now: float) -> str:
    """Return the ``updated_at[gte]`` bound the open-order read sends.

    The extra 12 hours keep the window between ``WINDOW_DAYS`` and ``WINDOW_DAYS`` + 1
    calendar days in US Eastern Time across a daylight-saving change, with no time-zone
    database.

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
