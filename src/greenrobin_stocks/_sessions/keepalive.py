"""The keep-alive rule: when a session is due for renewal by its age.

A client built with a keep-alive age renews, before its next call, a session older than that
age. Age is counted from the record's ``issued_at``, so a session of unknown age (a token
login's session, or the session file it stored) is never due until a renewal records an
issue time; a session without a refresh token or a device token can't be refreshed, so it is
never due either. The rule is plain: it sends nothing and records nothing. The setting's
check is ``settings.check_keep_alive_age``.
"""

from greenrobin_stocks._sessions.record import SessionRecord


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
