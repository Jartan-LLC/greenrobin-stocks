"""The session settings, validated and resolved when a client is built.

The sessions package's ``CLIENT_DOC`` states the settings and how the session file's path is
resolved; this module applies those rules.
"""

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from greenrobin_stocks._inputs.flag_input import check_bool

if TYPE_CHECKING:
    from greenrobin_stocks._sessions import SessionConstructArgs

# The session file's name ends with this; another slot's file beside it is named from it.
SESSION_FILE_SUFFIX = ".session.json"


@dataclass(frozen=True, slots=True)
class SessionSettings:
    """One client's session settings, as validated and resolved.

    Attributes:
        session_file: The session file's absolute path.
        store_session: Whether a login stores the session in that file.
        expires_in: The token lifetime asked for at login, in seconds.
        scope: The token scope asked for at login.
        keep_alive_age: The keep-alive age in seconds, or ``None`` when the keep-alive is off.
    """

    session_file: Path
    store_session: bool
    expires_in: int
    scope: str
    keep_alive_age: float | None


def resolve_settings(settings: "SessionConstructArgs") -> SessionSettings:
    r"""Validate the session settings and resolve the file's path.

    Args:
        settings: The constructor's session settings.

    Returns:
        The resolved settings.

    Raises:
        TypeError: A setting has a type it doesn't accept; the message names it.
        ValueError: A setting is outside the range ``CLIENT_DOC`` states, or ``session_name``
            holds ``/``, ``..`` or the system's path separator (``\`` on Windows); the
            message names it.
        RuntimeError: ``session_dir`` names no directory and there is no home directory,
            or starts with a ``~`` or ``~user`` that can't be expanded.
    """
    session_file = _directory(settings["session_dir"]) / _file_name(settings["session_name"])
    return SessionSettings(
        session_file=session_file,
        store_session=check_bool("store_session", settings["store_session"]),
        expires_in=_expires_in(settings["expires_in"]),
        scope=_scope(settings["scope"]),
        keep_alive_age=check_keep_alive_age(settings["keep_alive_age"]),
    )


def _refuse(setting: str, expected: str, value: object) -> TypeError:
    return TypeError(f"{setting} must be {expected}, not {type(value).__name__}")


def _directory(value: object) -> Path:
    expected = "a str, an os.PathLike giving a str, or None"
    if value is None:
        directory = ""
    elif isinstance(value, str):
        directory = value
    elif isinstance(value, os.PathLike):
        directory = os.fspath(cast("os.PathLike[str] | os.PathLike[bytes]", value))
        if not isinstance(directory, str):
            raise _refuse("session_dir", expected, directory)
    else:
        raise _refuse("session_dir", expected, value)
    if directory == "":
        return Path.home() / ".tokens"
    # A leading ``~`` is expanded, as callers mean: taken literally, it would name a ``./~``
    # directory in the working directory, often a checkout.
    # ``expanduser`` raises ``RuntimeError`` for one it can't expand, before anything is written.
    path = Path(directory).expanduser()
    if path.is_absolute():
        return path
    # Joined to the working directory and normalized, as 3.4.16 did, so a relative path a 3.x
    # caller passes names the same directory.
    return Path(os.path.normpath(Path.cwd() / path))


def _file_name(value: object) -> str:
    if not isinstance(value, str):
        raise _refuse("session_name", "a str", value)
    # ``/`` on every system, plus the running system's own separators (``\`` on Windows).
    separators = list(dict.fromkeys(s for s in ("/", os.sep, os.altsep) if s))
    if ".." in value or any(s in value for s in separators):
        refused = " and no ".join(f"'{s}'" for s in [*separators, ".."])
        msg = f"session_name must hold no {refused}: it is part of the session file's name"
        raise ValueError(msg)
    return f"robinhood{value}{SESSION_FILE_SUFFIX}"


def _expires_in(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse("expires_in", "an int", value)
    if value < 1:
        msg = f"expires_in must be at least 1 second, not {value}"
        raise ValueError(msg)
    return value


def _scope(value: object) -> str:
    if not isinstance(value, str):
        raise _refuse("scope", "a str", value)
    return value


_KEEP_ALIVE_RULE = (
    "keep_alive_age must be a positive number of seconds, or None to turn the keep-alive off"
)


def check_keep_alive_age(value: object) -> float | None:
    """Check the ``keep_alive_age`` a constructor was given, as the request timeout is checked.

    Args:
        value: The setting as the caller passed it.

    Returns:
        The age in seconds as a ``float``, or ``None`` when the keep-alive is off.

    Raises:
        TypeError: ``value`` is neither ``None`` nor an ``int`` or ``float`` (a ``bool``
            counts as neither); the message names the setting and the type.
        ValueError: ``value`` is zero, negative, NaN or infinite, or an ``int`` too large for
            a ``float``; the message names the setting and, except for an ``int`` too large for
            a ``float``, the value.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{_KEEP_ALIVE_RULE}, not {type(value).__name__}"
        raise TypeError(msg)
    try:
        seconds = float(value)
    except OverflowError:
        msg = f"{_KEEP_ALIVE_RULE}, not an int too large for a float"
        raise ValueError(msg) from None
    if not 0 < seconds < math.inf:  # NaN fails both comparisons
        msg = f"{_KEEP_ALIVE_RULE}, not {value!r}"
        raise ValueError(msg)
    return seconds
