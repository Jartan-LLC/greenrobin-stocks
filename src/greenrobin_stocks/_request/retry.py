"""The retry policy for a 429 or 503: how long ``Retry-After`` asks, and whether to retry.

The rule this applies is stated once, in the clients' ``max_retries`` entry
(``MAX_RETRIES_DOC`` in ``settings.py``). Pure functions: no effect, no state.
"""

import email.utils
from datetime import UTC

from greenrobin_stocks._request.settings import BACKOFF, MAX_RETRY_WAIT


def retry_after_seconds(value: str | None, *, now: float) -> float | None:
    """Return the wait a ``Retry-After`` value asks for, in seconds.

    Args:
        value: The header's first value, or ``None`` when the answer has none.
        now: The current time, in seconds since the epoch, for an HTTP date.

    Returns:
        The seconds for ASCII digits; for an HTTP date (a naive one read as UTC), the
        seconds until it, ``0.0`` once it has passed; ``None`` for anything else.

    >>> retry_after_seconds(" 2 ", now=0.0)
    2.0
    >>> retry_after_seconds("Thu, 01 Jan 1970 00:00:10 GMT", now=4.0)
    6.0
    >>> retry_after_seconds("soon", now=0.0) is None
    True
    """
    if value is None:
        return None
    text = value.strip()
    if text.isascii() and text.isdigit():
        return float(text)
    try:
        date = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=UTC)
    return max(0.0, date.timestamp() - now)


def retry_wait(
    *,
    method: str,
    retries: int,
    waited: float,
    asked: float | None,
    max_retries: int,
) -> float | None:
    """Return how long to wait before sending a request answered 429 or 503 again.

    Args:
        method: The request's method; only a GET is retried.
        retries: The retries this logical request has used.
        waited: The seconds it has waited before them.
        asked: The wait ``Retry-After`` asked for, or ``None`` when none was readable.
        max_retries: The client's retry limit.

    Returns:
        The wait, ``asked`` or else the backoff step for this retry, the last step for
        every retry past the steps; ``None`` to give up: for a method other than GET, once
        ``max_retries`` are used, or when the wait is longer than what is left of
        ``MAX_RETRY_WAIT``.
    """
    if method != "GET" or retries >= max_retries:
        return None
    pause = BACKOFF[min(retries, len(BACKOFF) - 1)] if asked is None else asked
    if pause > MAX_RETRY_WAIT - waited:
        return None
    return pause
