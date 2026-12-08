"""Session renewal: the one routine that sends the refresh grant, single-flight however shared.

Every trigger (``login``'s refused point, the session hook's two calls, the keep-alive inside
the first of them, and the public refresh) calls ``renew`` with the record it found stale; the
trigger decides whether to renew, and ``renew`` decides how. Under the session file's locks
(storing off: a lock name of the client's own), in this order:

1. The client's current pair differs from ``stale``: another user of this client renewed, so
   there is nothing to do.
2. Storing on, the file holds a usable pair other than ``stale`` and other than the one it
   held when the client last read or wrote it (``Session.synced``): another sharer saved it
   since, so the client adopts that pair, sending nothing. A client with no synced pair (its
   login's save failed) adopts nothing: no sharer can have rotated a pair it never saved, so
   the file holds an older pair or another login's. A client whose session records a
   username adopts only a pair recorded for the same username, compared as the login
   compares them; any other pair raises ``SessionUsernameMismatchError``, nothing changed.
3. ``stale`` is the pair a renewal already failed to refresh: ``FullLoginRequiredError``,
   nothing sent.
4. ``stale`` has no refresh token or no device token: it is marked dead, and the same.
5. ``stale`` is held off (``SessionState.renewal_hold``) after a refresh of it that left the
   pair (step 6 sets the hold), until the hold's time passes or the client's pair changes.
   A hold set by a 429 or 503 holds off each trigger in ``HELD_TRIGGERS``, the session
   hook's renewals; one set by a connection failure, only the keep-alive. A held
   keep-alive has nothing to do; the others raise ``RetryLaterError`` for the refresh,
   nothing sent, ``status`` and ``body`` ``None`` and ``retry_after`` the time left.
   ``login`` and ``refresh_token`` are the caller asking for a refresh, so they are never
   held off: they send it, and the pair it brings ends the hold.
6. The refresh, sent once and never again, unless a cancellation or ``KeyboardInterrupt``
   ends the send before the answer: ``stale`` is then left live, and a later renewal sends
   it again. Robinhood's new pair is adopted and saved to the file, a save that succeeds
   making it the synced pair; a 429 or 503 raises ``RetryLaterError``, and a failure before
   the connection was made raises the request path's exception (``unsent``), each with the
   session unchanged. Before the lock is released, so that the callers waiting for it see
   the hold, a 429 or 503 holds ``stale`` off, whichever trigger sent the refresh, and so
   does a connection failure of the keep-alive's refresh, for ``KEEP_ALIVE_RETRY_SECONDS``
   or a longer ``retry_after`` of the ``RetryLaterError``. Any other failure, or an answer
   without a new pair, marks ``stale`` dead and raises ``FullLoginRequiredError``.

A pair marked dead stays the current one: the client stays logged in and its header and file
are left as they are, so each later renewal of it raises without sending, until a login
replaces the session or the file holds a new pair (step 2).

A logout takes no lock, and a login takes it only to read and to save the file, so either
may replace the session while a renewal waits for the file or for Robinhood. The renewal then
adopts, marks and logs nothing (each change goes through ``replace_current``), so it never
brings back a session the client has left; storing on, it still saves a pair Robinhood
rotated to, since the file's pair no longer works.

The refresh is sent unhooked: the session hook would call ``renew``, whose named lock isn't
re-entrant.

The session hook's two calls are ``before_request``, which renews a session whose pair is dead,
which has no access token, or whose token is within ``RENEW_MARGIN_SECONDS`` of the end of its
``expires_in``; and ``after_unauthorized``, which renews once when a request carrying the
current pair is answered 401. Each reads the current session once, without a lock, and
``renew`` checks it again under the lock.

Records go to this module's logger: an INFO when a renewal gives the client a new pair,
rotated or adopted from the file, a WARNING when the renewed session can't be saved, and a
WARNING when a keep-alive renewal fails and the request goes ahead with the current token.
None quotes a token or the file's content.
"""

import logging
from dataclasses import replace
from typing import Final, cast

import httpx2

from greenrobin_stocks._core import ClientState, LockHandle, Routine, lock
from greenrobin_stocks._request import (
    JSONValue,
    RequestFailedError,
    RetryLaterError,
    request,
)
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.errors import (
    FullLoginRequiredError,
    SessionUsernameMismatchError,
)
from greenrobin_stocks._sessions.keepalive import keep_alive_due
from greenrobin_stocks._sessions.state import (
    AUTHORIZATION,
    RenewalHold,
    Session,
    SessionRecord,
    SessionState,
    lifetime,
    may_use,
    replace_current,
    text,
)
from greenrobin_stocks._sessions.store import failure_reason, load, locked, save

logger = logging.getLogger(__name__)

# How long before the end of its ``expires_in`` a token counts as expired, in seconds.
RENEW_MARGIN_SECONDS: Final = 60
# The least a pair is held off (step 6 of the module docstring). A minute is little beside a
# keep-alive age of hours, yet a client calling in a loop then sends the failing endpoint one
# refresh a minute rather than one before every call.
KEEP_ALIVE_RETRY_SECONDS: Final = 60
# The triggers that name a renewal in the records; ``refresh.TRIGGER`` names the public
# refresh's. Only those in ``HELD_TRIGGERS`` are held off.
LOGIN_TRIGGER: Final = "login"
KEEP_ALIVE_TRIGGER: Final = "keep_alive"
BEFORE_REQUEST_TRIGGER: Final = "before_request"
AFTER_UNAUTHORIZED_TRIGGER: Final = "after_unauthorized"
# The triggers a hold can hold off, as step 5 of the module docstring says.
HELD_TRIGGERS: Final = frozenset(
    {KEEP_ALIVE_TRIGGER, BEFORE_REQUEST_TRIGGER, AFTER_UNAUTHORIZED_TRIGGER}
)

ROTATED: Final = "The session was renewed (%s): Robinhood rotated the pair"
ADOPTED: Final = "The session was renewed (%s) from the pair another sharer saved in %s"
SAVE_FAILED: Final = (
    "The renewed session could not be saved to %s (%s); this client goes on with it, and other "
    "sharers of the file will need a full login"
)
KEEP_ALIVE_FAILED: Final = (
    "The keep-alive renewal failed (%s); the request goes ahead with the current access token, "
    "and the keep-alive tries the renewal again in %g seconds"
)


def before_request(state: ClientState) -> Routine[None]:
    """The session hook's call before each send: renew a session that is stale or too old.

    The current session is stale when its pair is dead, when it has no access token, or when
    its token's ``issued_at + expires_in`` is at most ``RENEW_MARGIN_SECONDS`` away. A session
    that records no ``expires_in`` is never stale by the clock: it renews on a 401, or for the
    keep-alive.

    Otherwise, when the session is due by the client's keep-alive age (``keep_alive_due``,
    judged at one clock reading), it is renewed for the keep-alive. When that renewal adopted
    a pair another sharer saved which is itself due, the adopted pair is renewed once more. So
    one call makes at most two ``renew`` calls, and at most one refresh: the first sent none
    when the second is made.

    When a keep-alive renewal's refresh is answered 429 or 503, or its connection is never
    made, and the current session is not stale, the request goes ahead with its access token
    and a WARNING names the status or the connection failure and the wait; a stale session
    raises the failure instead. The pair is then held off as the module docstring's steps 5
    and 6 say.

    Args:
        state: The state of the client whose request it is.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: The session is stale, and Robinhood answered its refresh 429 or 503
            or its renewal was held off; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent, and
            the session is stale; nothing changed.
        OSError: With ``store_session`` on, the session file, its lock file or their directory
            can't be read, created or locked, for a keep-alive renewal too, whose access token
            still works; nothing was sent, nothing changed.
    """
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None:
        return
    if _stale(state, current):
        yield from renew(state, current.record, BEFORE_REQUEST_TRIGGER)
        return
    now = state.clock.now()
    if not _keep_alive_wanted(sessions, current.record, now):
        return
    try:
        yield from renew(state, current.record, KEEP_ALIVE_TRIGGER)
        adopted = sessions.current
        if adopted is not None and _keep_alive_wanted(sessions, adopted.record, now):
            yield from renew(state, adopted.record, KEEP_ALIVE_TRIGGER)
    except RequestFailedError as error:
        kept = _pair_kept(error)
        # Judged again now: the failed renewal took time, and may have adopted another pair.
        latest = sessions.current
        if kept is None or latest is None or _stale(state, latest):
            raise
        logger.warning(KEEP_ALIVE_FAILED, *kept)


def after_unauthorized(state: ClientState, refused: httpx2.Request) -> Routine[None]:
    """The session hook's call on a 401: renew the session the refused request carried.

    A request that carried another ``Authorization`` than the current session gives was sent
    with an older pair, which the client has already moved on from: nothing to renew, and the
    resend carries the current one.

    Args:
        state: The state of the client whose request it is.
        refused: The request that was answered 401, with the ``Authorization`` it was sent with.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: Robinhood answered the refresh 429 or 503, or the renewal was held
            off; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
        OSError: With ``store_session`` on, the session file, its lock file or their directory
            can't be read, created or locked; nothing was sent, nothing changed.
    """
    current = state.get(SessionState).current
    if current is not None and refused.headers.get(AUTHORIZATION) == current.record.authorization():
        yield from renew(state, current.record, AFTER_UNAUTHORIZED_TRIGGER)


def _keep_alive_wanted(sessions: SessionState, record: SessionRecord, now: float) -> bool:
    held = _held(sessions, record, now, KEEP_ALIVE_TRIGGER)
    return held is None and keep_alive_due(record, sessions.keep_alive_age, now)


def _held(
    sessions: SessionState, record: SessionRecord, now: float, trigger: str
) -> RenewalHold | None:
    """The hold on ``trigger``'s renewal of ``record`` at ``now``, or ``None``."""
    hold = sessions.renewal_hold
    if trigger not in HELD_TRIGGERS or hold is None:
        return None
    if not hold.pair.same_pair(record) or now >= hold.until:
        return None
    if hold.status is None and trigger != KEEP_ALIVE_TRIGGER:
        return None
    return hold


def _pair_kept(error: RequestFailedError) -> tuple[str, float] | None:
    """For a refresh failure that left the pair as it was, its kind and the pair's hold.

    Returns:
        The kind, for the record, and the seconds to hold the pair off, never less than
        ``KEEP_ALIVE_RETRY_SECONDS``; ``None`` for any other failure.
    """
    # A 502 or 504 counts as any other failure, unlike a 429 or 503: a gateway answers it after
    # forwarding the refresh, which may have reached Robinhood and rotated the pair.
    if isinstance(error, RetryLaterError):
        # A Retry-After of 0, or a date already past, would let the next call send the refresh
        # again.
        wait = max(error.retry_after or 0.0, KEEP_ALIVE_RETRY_SECONDS)
        return f"status {error.status}", wait
    if unsent(error):
        return "connection failure", KEEP_ALIVE_RETRY_SECONDS
    return None


def _stale(state: ClientState, current: Session) -> bool:
    record = current.record
    if current.dead is not None or record.access_token is None:
        return True
    if record.issued_at is None or record.expires_in is None:
        return False
    return state.clock.now() >= record.issued_at + record.expires_in - RENEW_MARGIN_SECONDS


def renew(state: ClientState, stale: SessionRecord, trigger: str) -> Routine[None]:
    """Renew the client's session, which the caller found stale, once however it is shared.

    The caller holds none of the session file's locks, and ``stale`` is the client's current
    record when the caller read it. On return, the client's current session is the renewed
    or adopted one, the one another user of the client renewed meanwhile, the one a login or
    logout left meanwhile, or, for the keep-alive, ``stale`` while it is held off.

    Args:
        state: The client's state.
        stale: The record the caller found stale.
        trigger: Who renews, for the records, such as ``LOGIN_TRIGGER``; which triggers are held
            off is step 5 of the module docstring.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: Robinhood answered the refresh 429 or 503, or ``trigger``'s renewal
            of ``stale`` was held off; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
        OSError: With ``store_session`` on, the session file, its lock file or their directory
            can't be read, created or locked; nothing was sent, nothing changed.
    """
    sessions = state.get(SessionState)
    settings = sessions.settings
    handle: LockHandle
    if settings.store_session:
        handle = yield from locked(settings.session_file)
    else:
        handle = yield from lock(sessions.private_lock_name)
    try:
        yield from _renew_locked(state, stale, trigger)
    finally:
        handle.release()


def _renew_locked(state: ClientState, stale: SessionRecord, trigger: str) -> Routine[None]:
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None or not current.record.same_pair(stale):
        return
    settings = sessions.settings
    if settings.store_session:
        found = yield from load(settings.session_file)
        if found is not None and _adoptable(found, stale, current.synced):
            if not may_use(current.record.username, found.username):
                raise SessionUsernameMismatchError(settings.session_file)
            adopted = replace(current, record=found, dead=None, synced=found)
            if replace_current(state, current, adopted):
                logger.info(ADOPTED, trigger, settings.session_file)
            return
    if current.dead is not None and current.dead.same_pair(stale):
        raise FullLoginRequiredError()
    if stale.refresh_token is None or stale.device_token is None:
        _mark_dead(state, current, stale)
        raise FullLoginRequiredError()
    now = state.clock.now()
    hold = _held(sessions, stale, now, trigger)
    if hold is not None:
        # The keep-alive meets a hold here when it passed ``before_request``'s check while
        # another caller's refresh was in flight.
        if trigger == KEEP_ALIVE_TRIGGER:
            return
        raise RetryLaterError(
            method="POST",
            url=wire.TOKEN_URL,
            detail=f"not sent; the last refresh was answered {hold.status}",
            retry_after=hold.until - now,
        )
    try:
        renewed = yield from _refresh(state, stale, current)
    except RequestFailedError as error:
        _hold_off(state, stale, error, trigger)
        raise
    yield from _take_refreshed(state, current, renewed, trigger)


def _take_refreshed(
    state: ClientState, current: Session, renewed: SessionRecord, trigger: str
) -> Routine[None]:
    """Make ``renewed`` current unless a login or logout replaced ``current``.

    Called under the lock, after the refresh. With storing on, ``renewed`` is saved either way,
    as the module docstring says.
    """
    rotated = replace(current, record=renewed, dead=None)
    if replace_current(state, current, rotated):
        logger.info(ROTATED, trigger)
    settings = state.get(SessionState).settings
    if not settings.store_session:
        return
    try:
        yield from save(settings.session_file, renewed)
    except OSError as error:
        logger.warning(SAVE_FAILED, settings.session_file, failure_reason(error))
        return
    replace_current(state, rotated, replace(rotated, synced=renewed))


def _hold_off(
    state: ClientState, stale: SessionRecord, error: RequestFailedError, trigger: str
) -> None:
    """Hold ``stale`` off after ``trigger``'s refresh of it failed with ``error``, if it should.

    Called under the lock, as step 6 of the module docstring says.
    """
    kept = _pair_kept(error)
    status = error.status if isinstance(error, RetryLaterError) else None
    if kept is not None and (trigger == KEEP_ALIVE_TRIGGER or status is not None):
        hold = RenewalHold(stale, state.clock.now() + kept[1], status)
        state.get(SessionState).renewal_hold = hold


def _adoptable(found: SessionRecord, stale: SessionRecord, synced: SessionRecord | None) -> bool:
    return synced is not None and not found.same_pair(stale) and not found.same_pair(synced)


def _mark_dead(state: ClientState, current: Session, stale: SessionRecord) -> None:
    replace_current(state, current, replace(current, dead=stale))


def _refresh(state: ClientState, stale: SessionRecord, current: Session) -> Routine[SessionRecord]:
    """Send the refresh grant once; return the renewed record, or mark ``stale`` dead and raise.

    Each failure is classified in its ``except`` clause and raised after the ``try``, so the
    ``FullLoginRequiredError`` chains its cause and no context. A failure that left nothing
    sent raises as the request path raised it, ``stale`` untouched: Robinhood can't have
    rotated a pair it never saw. The grant is one send (unhooked, and a POST isn't retried),
    so ``unsent`` speaks for the whole refresh.
    """
    sessions = state.get(SessionState)
    settings = sessions.settings
    body: dict[str, JSONValue] = {
        "grant_type": "refresh_token",
        "refresh_token": stale.refresh_token,
        "device_token": stale.device_token,
        "client_id": wire.CLIENT_ID,
        "scope": stale.scope or settings.scope,
        "expires_in": stale.expires_in or settings.expires_in,
    }
    issued_at = state.clock.now()
    failure: RequestFailedError | None = None
    renewed: SessionRecord | None = None
    try:
        answer = yield from request(state, "POST", wire.TOKEN_URL, json=body, hooked=False)
    except RetryLaterError:
        raise
    except RequestFailedError as error:
        if unsent(error):
            raise
        failure = error
    else:
        renewed = _renewed_record(answer, stale, issued_at)
    if renewed is not None:
        return renewed
    _mark_dead(state, current, stale)
    if failure is not None:
        raise FullLoginRequiredError() from failure
    raise FullLoginRequiredError()


# Apart from ``login._token_record`` on purpose; that function's comment says why.
def _renewed_record(
    answer: JSONValue, stale: SessionRecord, issued_at: float
) -> SessionRecord | None:
    """The record a refresh answer gives, typed as the store reads it; ``None`` without a pair."""
    if not isinstance(answer, dict):
        return None
    value = cast("dict[str, JSONValue]", answer)
    access_token = text(value.get("access_token"))
    refresh_token = text(value.get("refresh_token"))
    if access_token is None or refresh_token is None:
        return None
    return SessionRecord(
        token_type=text(value.get("token_type")) or stale.token_type,
        access_token=access_token,
        refresh_token=refresh_token,
        device_token=stale.device_token,
        issued_at=issued_at,
        expires_in=lifetime(value.get("expires_in")),
        scope=text(value.get("scope")),
        username=stale.username,
    )
