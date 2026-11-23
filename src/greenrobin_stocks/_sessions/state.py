"""The login state a caller reads, the session state each client holds, and the session's rules.

A client's current session is one immutable value, replaced by one assignment, so a reader
on another thread sees the session before a change or after it, never a mix. Every login and
logout installs a new value, so a renewal that read a session can tell, with
``replace_current``, whether that session is still the client's before it acts on it.

The rules a ``SessionRecord`` built from JSON follows live here, for the login's answer, the
refresh's answer and the session file alike: ``text`` for its strings (the verification reads
its answers with it too), ``lifetime`` for its ``expires_in``, and
``SessionRecord.authorization`` for the ``Authorization`` header it gives, which
``make_current`` sets. ``same_username`` is the one comparison of usernames, and ``may_use``
the one rule for whose session a client may take, for the login and the renewal alike; the
checks before a full login replaces the file are looser, as ``may_use``'s docstring says.
"""

import itertools
import threading
from dataclasses import dataclass, field
from enum import StrEnum, auto
from pathlib import Path
from typing import Final, cast

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._sessions.settings import SessionSettings

AUTHORIZATION: Final = "Authorization"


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
        session_file: The session file the current login is tied to, or ``None`` when the
            client is logged out or doesn't store its session.
    """

    logged_in: bool
    kind: LoginKind | None
    session_file: Path | None


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """One session: the tokens and what is known of their age, as the session file holds them.

    ``None`` marks an absent value. A token login's file holds none but the first four values,
    so its age and its username are unknown.

    Attributes:
        token_type: The tokens' type, such as ``Bearer``.
        access_token: The access token, absent after a login from a refresh token alone.
        refresh_token: The refresh token.
        device_token: The device token the tokens were issued to.
        issued_at: When the tokens were issued, in seconds since the epoch on the saving
            client's clock.
        expires_in: The access token's lifetime from ``issued_at``, in seconds.
        scope: The tokens' scope.
        username: The username the full login that made the session was given; absent after
            a token login.
    """

    token_type: str
    # Every token stays out of the repr, so a record or ``Session`` printed by a log or a
    # traceback shows none.
    access_token: str | None = field(repr=False)
    refresh_token: str | None = field(repr=False)
    device_token: str | None = field(repr=False)
    issued_at: float | None
    expires_in: int | None
    scope: str | None
    # Kept out of the repr as the tokens are: it is half of the account's credentials.
    username: str | None = field(repr=False)

    def same_pair(self, other: "SessionRecord") -> bool:
        """Whether ``other`` holds the same access and refresh tokens as this record.

        Args:
            other: The record to compare with.

        Returns:
            True when both tokens are equal.
        """
        return (self.access_token, self.refresh_token) == (other.access_token, other.refresh_token)

    def authorization(self) -> str | None:
        """Return the ``Authorization`` header this record gives.

        Returns:
            The token type and the access token, or ``None`` when there is no access token.
        """
        if self.access_token is None:
            return None
        return f"{self.token_type} {self.access_token}"


@dataclass(frozen=True, slots=True)
class Session:
    """A client's current session: its record, how it was obtained, its file and its marks.

    Pairs in ``dead`` and ``synced`` are compared with ``SessionRecord.same_pair``, so a
    record carries each.

    Attributes:
        record: The session's record.
        kind: How the client logged in.
        session_file: The session file read or written, or ``None`` when storing is off.
        dead: The pair a renewal failed to refresh, which no later renewal sends again.
        synced: Storing on, the pair the session file held when this client last read it or
            wrote it; ``None`` with storing off, or after a login whose save failed until a
            save succeeds. A failed save leaves it unchanged: the file then holds this pair,
            or one another sharer saved since, which alone is newer than the client's own.
    """

    record: SessionRecord
    kind: LoginKind
    session_file: Path | None
    dead: SessionRecord | None = None
    synced: SessionRecord | None = None


@dataclass(frozen=True, slots=True)
class RenewalHold:
    """A refresh that failed leaving its pair: no renewal of that pair until a time.

    A refresh answered 429 or 503 holds off the session hook's renewals of the pair (the
    keep-alive, before a request and on a 401); one whose connection was never made holds off
    only the keep-alive's. A login or ``refresh_token`` call is never held off. It holds only
    while ``pair`` is the client's current pair, compared with ``SessionRecord.same_pair``, so
    any renewal, login or logout that changes the pair ends it.

    Attributes:
        pair: The record whose refresh failed.
        until: When the pair may be renewed again, on the client's clock.
        status: The status Robinhood answered the refresh with, 429 or 503; ``None`` when
            the refresh's connection was never made.
    """

    pair: SessionRecord
    until: float
    status: int | None


def text(value: object, *path: str) -> str | None:
    """Return the non-empty ``str`` at ``path`` through nested JSON objects, or ``None``.

    Args:
        value: The JSON value.
        *path: The keys to follow; none reads ``value`` itself.

    Returns:
        The string, or ``None`` when a level isn't an object or the value isn't a non-empty
        ``str``.
    """
    for key in path:
        if not isinstance(value, dict):
            return None
        value = cast("dict[str, object]", value).get(key)
    return value if isinstance(value, str) and value else None


def lifetime(value: object) -> int | None:
    """Return ``value`` as an ``expires_in``, or ``None`` when it isn't one.

    Args:
        value: The JSON value.

    Returns:
        ``value`` when it is an ``int`` of at least 1, not a ``bool`` and not too large for a
        float, else ``None``. One too large for a float would make every clock check that
        adds it to a time raise ``OverflowError``, so it reads as no lifetime.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    try:
        float(value)
    except OverflowError:
        return None
    return value


def same_username(left: str, right: str) -> bool:
    """Whether two usernames name one account: equal once trimmed and case-folded.

    Args:
        left: One username.
        right: The other.

    Returns:
        True when they match ignoring case and leading or trailing spaces.

    Examples:
        >>> same_username("Ann@Example.com ", "ann@example.com")
        True
    """
    return left.strip().casefold() == right.strip().casefold()


def may_use(username: str | None, recorded: str | None) -> bool:
    """Whether a client with ``username`` may take a session recorded for ``recorded``.

    A client with no username (a token login's, or a login whose username is left to the
    prompt) may take any session. One with a username takes only a session recorded for the
    same username: one recorded for none, such as a token login's, says nothing of whose it
    is, so it is refused as another username's is.

    Two checks in ``login`` refuse only a session recorded for another username, on purpose:
    the check of a username typed at the prompt, and the check a full login's save makes.
    Neither takes the file's session. Each guards a full login that replaces it with a session
    recording the username, so a file that records none is replaced, not refused.

    Args:
        username: The client's username, or ``None`` or ``""`` for none.
        recorded: The username the session records, or ``None``.

    Returns:
        True when the client may take the session.

    Examples:
        >>> may_use("ann@example.com", "Ann@Example.com ")
        True
        >>> may_use("ann@example.com", None)
        False
        >>> may_use(None, "bob@example.com")
        True
    """
    if not username:
        return True
    return recorded is not None and same_username(username, recorded)


def make_current(state: ClientState, session: Session | None) -> None:
    """Make ``session`` the client's current session, its ``Authorization`` header first.

    Args:
        state: The client's state.
        session: The new current session, or ``None`` for none, which removes the header.
    """
    sessions = state.get(SessionState)
    with sessions.guard:
        _install(state, sessions, session)


def replace_current(state: ClientState, expected: Session, session: Session) -> bool:
    """Make ``session`` current, as ``make_current`` does, only while ``expected`` still is.

    Args:
        state: The client's state.
        expected: The session the caller read, which a login or logout may have replaced.
        session: The new current session.

    Returns:
        Whether ``session`` was made current.
    """
    sessions = state.get(SessionState)
    with sessions.guard:
        if sessions.current is not expected:
            return False
        _install(state, sessions, session)
    return True


def _install(state: ClientState, sessions: "SessionState", session: Session | None) -> None:
    header = None if session is None else session.record.authorization()
    if header is None:
        state.remove_header(AUTHORIZATION)
    else:
        state.set_header(AUTHORIZATION, header)
    sessions._set_current(session)  # pyright: ignore[reportPrivateUsage] -- SessionState's own setter, kept off its public methods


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
        # Held around each change of the session and its header, so a renewal's check that
        # its session is still current and its change are one step against a logout.
        self.guard = threading.Lock()
        self._current: Session | None = None
        # Set by ``renewal.renew`` under the lock; one assignment, so a reader sees a whole hold.
        self.renewal_hold: RenewalHold | None = None

    @property
    def current(self) -> Session | None:
        """The current session, or ``None``; ``make_current`` and ``replace_current`` replace it."""
        return self._current

    def _set_current(self, session: Session | None) -> None:
        """Replace the current session whole, in one assignment, with no guard and no header.

        Change the session through ``make_current`` or ``replace_current``, which call this
        under ``guard`` after setting the header.

        Args:
            session: The new current session, or ``None`` for none.
        """
        self._current = session
