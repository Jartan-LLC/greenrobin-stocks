"""The session file's format: a record to the file's bytes, and the bytes back to a record."""

import json
import math
from typing import Final

from greenrobin_stocks._sessions.record import SessionRecord, lifetime, text

_STR_KEYS: Final = ("access_token", "refresh_token", "device_token", "scope", "username")


def encode(record: SessionRecord) -> bytes:
    """Return the session file's content for ``record``: a JSON object of its present keys.

    Args:
        record: The session to store.

    Returns:
        The UTF-8 JSON bytes, keys in the record's order.
    """
    values = {
        "token_type": record.token_type,
        "access_token": record.access_token,
        "refresh_token": record.refresh_token,
        "device_token": record.device_token,
        "issued_at": record.issued_at,
        "expires_in": record.expires_in,
        "scope": record.scope,
        "username": record.username,
    }
    return json.dumps({key: value for key, value in values.items() if value is not None}).encode()


def decode(data: bytes) -> SessionRecord | None:
    """Read a session file's content, or ``None`` when it can't be used as a session.

    A usable file is a UTF-8 JSON object with a non-empty ``token_type`` and at least one of
    ``access_token`` and ``refresh_token``; every other key it holds has the type it should,
    ``issued_at`` is a number and ``expires_in`` an ``int`` of at least 1, and each converts
    to a finite float. A key that is null, or an empty string, is absent. Unknown keys are
    ignored.

    Args:
        data: The file's bytes.

    Returns:
        The record, or ``None`` for an unusable file.
    """
    try:
        payload: object = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        # ValueError: UnicodeDecodeError and JSONDecodeError both are. RecursionError: nested
        # deeper than the decoder goes.
        return None
    if not isinstance(payload, dict):
        return None
    found = {key: value for key, value in payload.items() if value not in (None, "")}  # pyright: ignore[reportUnknownVariableType] -- JSON values
    return _record(found)  # pyright: ignore[reportUnknownArgumentType] -- every value is checked there


def _record(found: dict[str, object]) -> SessionRecord | None:
    token_type = found.get("token_type")
    strings = {key: found.get(key) for key in _STR_KEYS}
    issued_at = found.get("issued_at")
    expires_in = found.get("expires_in")
    if not isinstance(token_type, str) or not all(
        value is None or isinstance(value, str) for value in strings.values()
    ):
        return None
    if strings["access_token"] is None and strings["refresh_token"] is None:
        return None
    if issued_at is not None and (
        isinstance(issued_at, bool)
        or not isinstance(issued_at, int | float)
        or not _finite(issued_at)
    ):
        return None
    seconds = lifetime(expires_in)
    if expires_in is not None and seconds is None:
        return None
    return SessionRecord(
        token_type=token_type,
        access_token=text(strings["access_token"]),
        refresh_token=text(strings["refresh_token"]),
        device_token=text(strings["device_token"]),
        issued_at=issued_at,
        expires_in=seconds,
        scope=text(strings["scope"]),
        username=text(strings["username"]),
    )


def _finite(number: float) -> bool:
    # JSON's NaN and Infinity, which no clock check would ever find due, and an integer too
    # large for a float, which makes the clock check raise.
    try:
        return math.isfinite(number)
    except OverflowError:
        return False
