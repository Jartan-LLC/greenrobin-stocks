"""The five session settings, validated and resolved once, when a client is built.

The session file's path is fixed for the client's life: a relative ``session_path`` is joined
to the working directory and the home directory is read here, so a later change of either
moves nothing.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from greenrobin_stocks._sessions import SessionConstructArgs


@dataclass(frozen=True, slots=True)
class SessionSettings:
    """One client's session settings, as validated and resolved.

    Attributes:
        session_file: The session file's absolute path.
        store_session: Whether a login stores the session in that file.
        expires_in: The token lifetime asked for at login, in seconds.
        scope: The token scope asked for at login.
        lock_name: The named lock that guards the session file in this process.
    """

    session_file: Path
    store_session: bool
    expires_in: int
    scope: str
    lock_name: str


def lock_name(session_file: Path) -> str:
    """Return the named lock's name for ``session_file``, one per file in the process.

    Args:
        session_file: The session file's resolved path.

    Returns:
        The lock name.
    """
    return f"greenrobin_stocks._sessions:{session_file}"


def resolve_settings(settings: "SessionConstructArgs") -> SessionSettings:
    """Validate the five session settings and resolve the session file's path.

    Args:
        settings: The constructor's session settings; ``keep_alive_age`` is not read.

    Returns:
        The resolved settings.

    Raises:
        TypeError: A setting has a type it doesn't accept; the message names it.
        ValueError: ``expires_in`` is below 1; the message names it.
        RuntimeError: ``session_path`` is unset and there is no home directory.
    """
    session_file = _directory(settings["session_path"]) / _file_name(settings["session_name"])
    return SessionSettings(
        session_file=session_file,
        store_session=_store_session(settings["store_session"]),
        expires_in=_expires_in(settings["expires_in"]),
        scope=_scope(settings["scope"]),
        lock_name=lock_name(session_file),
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
            raise _refuse("session_path", expected, directory)
    else:
        raise _refuse("session_path", expected, value)
    if directory == "":
        return Path.home() / ".tokens"
    path = Path(directory)
    if path.is_absolute():
        return path
    # As 3.4.16 does: joined to the working directory and normalized, ``~`` not expanded.
    return Path(os.path.normpath(Path.cwd() / path))


def _file_name(value: object) -> str:
    if not isinstance(value, str):
        raise _refuse("session_name", "a str", value)
    return f"robinhood{value}.session.json"


def _store_session(value: object) -> bool:
    if not isinstance(value, bool):
        raise _refuse("store_session", "a bool", value)
    return value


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
