"""The login state a caller reads, the session state each client holds, and the session's rules.

A client's current session is one immutable value, replaced by one assignment, so a reader
on another thread sees the session before a change or after it, never a mix. Every login and
logout installs a new value, so a renewal that read a session can tell, with
``SessionState.replace_current``, whether that session is still the client's before it acts on it.

``SessionRecord`` and the rules a record built from JSON follows live in ``record``;
``SessionState.make_current`` sets the ``Authorization`` header a record gives.
``same_username`` is the one comparison of usernames, and ``may_use`` the one rule for whose
session a client may take, for the login and the renewal alike; the checks before a full login
replaces the file are looser, as ``login``'s module docstring says. ``require_may_use`` and
``require_no_other_username`` raise for each kind of check, so every site raises alike.

``Session``'s methods are its only changes: each sets ``synced`` by one rule, and no other
module sets it. ``RenewalOutcome`` is what ``renewal.renew`` returns, ``Trigger`` who calls it,
and ``RenewalHold`` the hold it sets. ``SessionState.refused`` marks the pair a request was
answered 401 with, which ``renewal.before_request`` counts as stale.
"""

import itertools
import threading
from dataclasses import dataclass, replace
from enum import Enum, StrEnum, auto
from pathlib import Path
from typing import Final, TypeAlias

from greenrobin_stocks._core import ClientState
from greenrobin_stocks._sessions.errors import SessionUsernameMismatchError
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.settings import SessionSettings

AUTHORIZATION: Final = "Authorization"


class LoginKind(StrEnum):
    """How a client logged in; each value is its member's name in lower case.

    Attributes:
        FULL: A full login with the username and password, verified by app approval or SMS.
        STORED_SESSION: A login from the session file an earlier login stored.
        TOKEN: A login from an access or refresh token the caller held.
    """

    FULL = auto()
    STORED_SESSION = auto()
    TOKEN = auto()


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

    @classmethod
    def from_file(cls, record: SessionRecord, session_file: Path) -> "Session":
        """A stored session read from ``session_file``: the file's pair is the synced one.

        Args:
            record: The record the file holds, as the login takes it.
            session_file: The session file it was read from.

        Returns:
            The session, of kind ``LoginKind.STORED_SESSION``.
        """
        return cls(record, LoginKind.STORED_SESSION, session_file, synced=record)

    @classmethod
    def unsynced(
        cls, record: SessionRecord, kind: LoginKind, session_file: Path | None
    ) -> "Session":
        """A session with no synced pair: storing off, or a login not yet saved or whose save failed.

        Args:
            record: The session's record.
            kind: How the client logged in.
            session_file: The session file, or ``None`` with storing off.

        Returns:
            The session; ``saved`` gives it its synced pair once a save succeeds.
        """
        return cls(record, kind, session_file)

    def saved(self) -> "Session":
        """This session once its record was saved to the file: that pair is now the synced one."""
        return replace(self, synced=self.record)

    def adopted(self, found: SessionRecord) -> "Session":
        """This session holding ``found``, the pair another sharer saved in the file.

        The pair is live and, as the file holds it, the synced one.

        Args:
            found: The record read from the file.

        Returns:
            The session with ``found`` as its record and synced pair, and no dead pair.
        """
        return replace(self, record=found, dead=None, synced=found)

    def rotated(self, renewed: SessionRecord) -> "Session":
        """This session holding ``renewed``, the pair Robinhood rotated to, not yet saved.

        The synced pair stays: until a save succeeds (``saved``), the file holds it, or a pair
        another sharer saved since.

        Args:
            renewed: The record the refresh gave.

        Returns:
            The session with ``renewed`` as its record and no dead pair.
        """
        return replace(self, record=renewed, dead=None)

    def marked_dead(self, stale: SessionRecord) -> "Session":
        """This session with ``stale`` marked as the pair no renewal sends again; synced kept.

        Args:
            stale: The pair a renewal failed to refresh.

        Returns:
            The session with ``stale`` as its dead pair.
        """
        return replace(self, dead=stale)


class Trigger(StrEnum):
    """Who renews a session, for ``renewal.renew``; each value names the renewal in the records."""

    LOGIN = "login"
    KEEP_ALIVE = "keep_alive"
    BEFORE_REQUEST = "before_request"
    AFTER_UNAUTHORIZED = "after_unauthorized"
    REFRESH_TOKEN = "refresh_token"  # noqa: S105 -- the public refresh's name


@dataclass(frozen=True, slots=True)
class StatusAnswered:
    """A hold's kind: Robinhood answered the refresh with ``status``, 429 or 503.

    Attributes:
        status: The status of the answer.
    """

    status: int


@dataclass(frozen=True, slots=True)
class ConnectionFailed:
    """A hold's kind: the refresh's connection was never made."""


HoldKind: TypeAlias = StatusAnswered | ConnectionFailed


@dataclass(frozen=True, slots=True)
class RenewalHold:
    """A refresh that failed leaving its pair: renewals of that pair held off until a time.

    Which renewals each kind holds off, what sets it and what ends it are the *Held off* and
    *Refresh* rules of ``renewal``'s module docstring.

    Attributes:
        pair: The record whose refresh failed.
        until: When the pair may be renewed again, on the client's clock.
        kind: How the refresh failed.
    """

    pair: SessionRecord
    until: float
    kind: HoldKind


class OutcomeKind(Enum):
    """What a renewal that returned did, by the rules of ``renewal``'s module docstring."""

    ROTATED = auto()
    """Robinhood rotated the pair (*Refresh*), and the new pair is the client's current one."""

    ADOPTED = auto()
    """The client took the pair another sharer saved in the file (*Adopted*), sending nothing."""

    SUPERSEDED = auto()
    """The session ``renew`` was given is no longer the client's: another user of the client
    renewed it (*Superseded*), or a login or logout replaced it meanwhile."""

    HELD_OFF = auto()
    """The keep-alive's renewal was held off (*Held off*)."""


@dataclass(frozen=True, slots=True)
class RenewalOutcome:
    """What ``renewal.renew`` did, and the client's current session when it released the locks.

    Attributes:
        kind: What it did.
        session: The client's current session then, or ``None`` after a logout; the renewed or
            adopted one for ``ROTATED`` and ``ADOPTED``.
    """

    kind: OutcomeKind
    session: Session | None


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
    same username, so one recorded for none is refused as another username's is. The username
    rule in ``login``'s module docstring says where this applies and where it doesn't.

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


def require_may_use(username: str | None, recorded: str | None, session_file: Path) -> None:
    """Raise unless a client with ``username`` may take a session recorded for ``recorded``.

    The check of a given username before a login uses the file, and of a renewal's adopting a
    sharer's pair: ``may_use`` decides.

    Args:
        username: The client's username, or ``None`` or ``""`` for none.
        recorded: The username the session records, or ``None``.
        session_file: The session file, which the exception names.

    Raises:
        SessionUsernameMismatchError: ``may_use`` refuses the session.
    """
    if not may_use(username, recorded):
        raise SessionUsernameMismatchError(session_file)


def require_no_other_username(username: str, recorded: str | None, session_file: Path) -> None:
    """Raise when a session file records a username other than ``username``.

    The check before a full login replaces the file: a file that records none is replaced.

    Args:
        username: The login's username.
        recorded: The username the file records, or ``None``.
        session_file: The session file, which the exception names.

    Raises:
        SessionUsernameMismatchError: ``recorded`` is another username.
    """
    if recorded is not None and not same_username(username, recorded):
        raise SessionUsernameMismatchError(session_file)


_private_lock_numbers = itertools.count()
_private_lock_guard = threading.Lock()


def _private_lock_name() -> str:
    """Return a lock name no other lock in the process has, for one of a client's own locks.

    It can't be a session file's lock name (``locking.lock_name``): that one holds the file's
    absolute path, which never begins ``private:``.
    """
    with _private_lock_guard:
        number = next(_private_lock_numbers)
    return f"greenrobin_stocks._sessions:private:{number}"


class SessionState:
    """The sessions slot's state on one client, registered when the client is built.

    Every attribute is read-only; the session, the renewal hold and the refused mark change
    only through the methods below, each in one assignment, so a reader on another thread sees
    a whole value.
    """

    def __init__(self, *, settings: SessionSettings) -> None:
        """Hold the client's settings, with no current session.

        Args:
            settings: The validated session settings.
        """
        self._settings = settings
        # With storing off, renewal serialises on this name instead of the file's locks.
        self._private_lock_name = _private_lock_name()
        # Held by each login from ending the current login to its commit: logins take turns.
        self._login_lock_name = _private_lock_name()
        # Held around each change of the session and its header, so a renewal's check that
        # its session is still current and its change are one step against a logout.
        self._guard = threading.Lock()
        self._current: Session | None = None
        self._renewal_hold: RenewalHold | None = None
        self._refused: SessionRecord | None = None

    @property
    def settings(self) -> SessionSettings:
        """The client's validated session settings."""
        return self._settings

    @property
    def keep_alive_age(self) -> float | None:
        """The keep-alive age in seconds, or ``None`` when it is off, as ``settings`` holds it."""
        return self._settings.keep_alive_age

    @property
    def private_lock_name(self) -> str:
        """The lock name renewal serialises on with storing off, the client's own."""
        return self._private_lock_name

    @property
    def login_lock_name(self) -> str:
        """The lock name each login holds from ending the current login to its commit."""
        return self._login_lock_name

    @property
    def current(self) -> Session | None:
        """The current session, or ``None``; ``make_current`` and ``replace_current`` replace it."""
        return self._current

    @property
    def renewal_hold(self) -> RenewalHold | None:
        """The hold on renewing a pair whose refresh failed, or ``None``; ``hold_renewal`` sets it."""
        return self._renewal_hold

    def hold_renewal(self, hold: RenewalHold) -> None:
        """Replace the renewal hold, in one assignment; ``renewal.renew`` calls it under the lock.

        Args:
            hold: The new hold.
        """
        self._renewal_hold = hold

    @property
    def refused(self) -> SessionRecord | None:
        """The pair a request was last answered 401 with, or ``None``; ``mark_refused`` sets it.

        The mark names a pair, so a renewal or adoption that installs another pair ends it
        without writing to it; ``make_current`` clears it, so a login decides afresh.
        """
        return self._refused

    def mark_refused(self, record: SessionRecord) -> None:
        """Mark ``record``'s pair refused, in one assignment; ``after_unauthorized`` calls it.

        Args:
            record: The current record, whose ``Authorization`` a request was answered 401 with.
        """
        self._refused = record

    def make_current(self, state: ClientState, session: Session | None) -> None:
        """Make ``session`` current, its ``Authorization`` header on ``state`` first.

        Every login and logout installs its session here, so the refused mark is cleared too.

        Args:
            state: The client's state, which holds this slot state.
            session: The new current session, or ``None`` for none, which removes the header.
        """
        with self._guard:
            # Cleared before the install: a mark set after it is a 401 on the new pair, kept.
            self._refused = None
            self._install(state, session)

    def replace_current(self, state: ClientState, expected: Session, session: Session) -> bool:
        """Make ``session`` current, as ``make_current`` does, only while ``expected`` still is.

        Args:
            state: The client's state, which holds this slot state.
            expected: The session the caller read, which a login or logout may have replaced.
            session: The new current session.

        Returns:
            Whether ``session`` was made current.
        """
        with self._guard:
            if self._current is not expected:
                return False
            self._install(state, session)
        return True

    def _install(self, state: ClientState, session: Session | None) -> None:
        header = None if session is None else session.record.authorization()
        if header is None:
            state.remove_header(AUTHORIZATION)
        else:
            state.set_header(AUTHORIZATION, header)
        self._set_current(session)

    def _set_current(self, session: Session | None) -> None:
        """Replace the current session whole, in one assignment, with no guard and no header.

        Change the session through ``make_current`` or ``replace_current``, which call this
        under the guard after setting the header.

        Args:
            session: The new current session, or ``None`` for none.
        """
        self._current = session
