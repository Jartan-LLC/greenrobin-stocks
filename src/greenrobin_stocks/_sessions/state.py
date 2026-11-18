"""The login state a caller reads, and the session state each client holds.

A client's current session is one immutable value, replaced by one assignment, so a reader
on another thread sees the session before a change or after it, never a mix.
"""

import itertools
import threading
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path

from greenrobin_stocks._sessions.settings import SessionSettings


class LoginKind(StrEnum):
    """How a client logged in; each value is its member's name in lower case."""

    FULL = auto()
    """A full login with the username and password, verified by app approval or SMS."""

    STORED_SESSION = auto()
    """A login from the session file an earlier login stored."""

    TOKEN = auto()
    """A login from an access or refresh token the caller held."""


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginState:
    """A client's login state, as ``get_login_state`` reports it.

    Attributes:
        logged_in: Whether the client is logged in.
        kind: How it logged in, or ``None`` when it is logged out or the kind is unknown.
        session_file: The session file the current login read or wrote, or ``None`` when the
            client is logged out or doesn't store its session.
    """

    logged_in: bool
    kind: LoginKind | None
    session_file: Path | None


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """One session: the tokens and what is known of their age, as the session file holds them.

    ``None`` marks an absent value. A 3.4.16 file holds the first four values only, so its
    age is unknown.

    Attributes:
        token_type: The tokens' type, such as ``Bearer``.
        access_token: The access token, absent after a login from a refresh token alone.
        refresh_token: The refresh token.
        device_token: The device token the tokens were issued to.
        issued_at: When the tokens were issued, in seconds since the epoch on the saving
            client's clock.
        expires_in: The access token's lifetime from ``issued_at``, in seconds.
        scope: The tokens' scope.
    """

    token_type: str
    access_token: str | None
    refresh_token: str | None
    device_token: str | None
    issued_at: float | None
    expires_in: int | None
    scope: str | None

    def same_pair(self, other: "SessionRecord") -> bool:
        """Whether ``other`` holds the same access and refresh tokens as this record.

        Args:
            other: The record to compare with.

        Returns:
            True when both tokens are equal.
        """
        return (self.access_token, self.refresh_token) == (other.access_token, other.refresh_token)


@dataclass(frozen=True, slots=True)
class Session:
    """A client's current session: its record, how it was obtained, its file and its marks.

    Pairs in ``dead`` and ``retired`` are compared with ``SessionRecord.same_pair``, so a
    record carries each.

    Attributes:
        record: The session's record.
        kind: How the client logged in.
        session_file: The session file read or written, or ``None`` when storing is off.
        dead: The pair a renewal failed to refresh, which no later renewal sends again.
        retired: The pair this client last rotated away from; a file still holding it is
            one this client's own save failed to replace, so it is never adopted.
    """

    record: SessionRecord
    kind: LoginKind
    session_file: Path | None
    dead: SessionRecord | None = None
    retired: SessionRecord | None = None


_private_lock_numbers = itertools.count()
_private_lock_guard = threading.Lock()


def _private_lock_name() -> str:
    """Return a lock name no other client in the process has, for a client storing nothing."""
    with _private_lock_guard:
        number = next(_private_lock_numbers)
    return f"greenrobin_stocks._sessions:private:{number}"


class SessionState:
    """The sessions slot's state on one client, registered when the client is built."""

    def __init__(self, *, settings: SessionSettings, keep_alive_age: float | None) -> None:
        """Hold the client's settings, with no current session.

        Args:
            settings: The validated session settings.
            keep_alive_age: The validated keep-alive age in seconds, or ``None`` when it is off.
        """
        self.settings = settings
        self.keep_alive_age = keep_alive_age
        # With storing off, renewal serialises on this name instead of the file's locks.
        self.private_lock_name = _private_lock_name()
        self._current: Session | None = None

    @property
    def current(self) -> Session | None:
        """The current session, or ``None``; ``set_current`` replaces it."""
        return self._current

    def set_current(self, session: Session | None) -> None:
        """Replace the current session whole, in one assignment.

        Args:
            session: The new current session, or ``None`` for none.
        """
        self._current = session
