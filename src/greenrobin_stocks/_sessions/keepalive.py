"""The keep-alive rule: the ``keep_alive_age`` setting's check, and when a session is due by age.

A client built with a keep-alive age renews, before its next call, a session older than that
age. Age is counted from the record's ``issued_at``, so a session of unknown age (a token
login, or the file one stored) is never due until a renewal records an issue time; a session
without a refresh token or a device token can't be refreshed, so it is never due either. Both
functions are plain: they send nothing and record nothing.
"""

import math

from greenrobin_stocks._sessions.state import SessionRecord

_RULE = "keep_alive_age must be a positive number of seconds, or None to turn the keep-alive off"


# Checked here, beside its rule, rather than in ``SessionSettings``. No import forces this;
# moving it would take the field into ``SessionSettings`` too, and change how ``SessionState``
# and ``construct`` take it.
def check_keep_alive_age(value: object) -> float | None:
    """Check the ``keep_alive_age`` a constructor was given, as the request timeout is checked.

    Args:
        value: The setting as the caller passed it.

    Returns:
        The age in seconds as a ``float``, or ``None`` when the keep-alive is off.

    Raises:
        TypeError: ``value`` is neither ``None`` nor an ``int`` or ``float`` (a ``bool``
            counts as neither); the message names the setting and the type.
        ValueError: ``value`` is zero, negative, NaN or infinite; the message names the
            setting.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{_RULE}, not {type(value).__name__}"
        raise TypeError(msg)
    try:
        seconds = float(value)
    except OverflowError:
        raise ValueError(_RULE) from None
    if not 0 < seconds < math.inf:  # NaN fails both comparisons
        raise ValueError(_RULE)
    return seconds


def keep_alive_due(record: SessionRecord, age: float | None, now: float) -> bool:
    """Whether the keep-alive renews ``record`` before a call made at ``now``.

    Args:
        record: The session's record.
        age: The client's keep-alive age in seconds, or ``None`` when it is off.
        now: The client's clock, in seconds since the epoch.

    Returns:
        True when ``age`` is set, ``record`` has an issue time, a refresh token and a device
        token, and ``now`` is at or past ``issued_at + age``.
    """
    if age is None or record.issued_at is None:
        return False
    if not record.refresh_token or not record.device_token:
        return False
    return now >= record.issued_at + age
