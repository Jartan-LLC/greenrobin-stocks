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
5. For the keep-alive, ``stale`` is held off (``SessionState.keep_alive_hold``) after a
   keep-alive refresh of it that left the pair: nothing to do.
6. The refresh, sent once and never again, unless a cancellation or ``KeyboardInterrupt``
   ends the send before the answer: ``stale`` is then left live, and a later renewal sends
   it again. Robinhood's new pair is adopted and saved to the file, a save that succeeds
   making it the synced pair; a 429 or 503 raises ``RetryLaterError``, and a failure before
   the connection was made raises the request path's exception (``unsent``), each with the
   session unchanged, and for the keep-alive they hold ``stale`` off before the lock is
   released; any other failure, or an answer without a new pair, marks ``stale`` dead and
   raises ``FullLoginRequiredError``.

A pair marked dead stays the current one: the client stays logged in and its header and file
are left as they are, so each later renewal of it raises without sending, until a login
replaces the session or the file holds a new pair (step 2).

A login or logout doesn't take the lock, so one may replace the session while a renewal
waits for the file or for Robinhood. The renewal then adopts and marks nothing (each change
goes through ``replace_current``), so it never brings back a session the client has left;
storing on, it still saves a pair Robinhood rotated to, since the file's pair no longer
works.

The refresh is sent unhooked: the session hook would call ``renew``, whose named lock isn't
re-entrant.

The session hook's two calls are ``before_request``, which renews a session whose pair is dead,
which has no access token, or whose token is within ``RENEW_MARGIN_SECONDS`` of the end of its
``expires_in``; and ``after_unauthorized``, which renews once when a request carrying the
current pair is answered 401. Each reads the current session once, without a lock, and
``renew`` checks it again under the lock.

Records go to this module's logger: an INFO when a renewal rotates the pair or
adopts the file's, a WARNING when the renewed session can't be saved, and a WARNING when a
keep-alive renewal fails and the request goes ahead with the current token. None quotes a
token or the file's content.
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
    FULL_LOGIN_MESSAGE,
    FullLoginRequiredError,
    SessionUsernameMismatchError,
)
from greenrobin_stocks._sessions.keepalive import keep_alive_due
from greenrobin_stocks._sessions.state import (
    AUTHORIZATION,
    KeepAliveHold,
    Session,
    SessionRecord,
    SessionState,
    lifetime,
    replace_current,
    same_username,
    text,
)
from greenrobin_stocks._sessions.store import failure_reason, load, locked, save

logger = logging.getLogger(__name__)

# How long before the end of its ``expires_in`` a token counts as expired, in seconds.
RENEW_MARGIN_SECONDS: Final = 60
# The least the keep-alive waits before trying again a renewal that failed leaving the pair,
# and the wait when the ``RetryLaterError`` gave no ``retry_after`` or the connection was
# never made. A minute is little beside a keep-alive age of hours, yet a client calling in a
# loop then sends the failing endpoint one refresh a minute rather than one before every call.
KEEP_ALIVE_RETRY_SECONDS: Final = 60
# The trigger the keep-alive's renewals name in the records.
KEEP_ALIVE_TRIGGER: Final = "keep_alive"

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
    that records no ``expires_in`` is never stale by the clock: it renews only on a 401.

    Otherwise, when the session is due by the client's keep-alive age (``keep_alive_due``,
    judged at one clock reading), it is renewed for the keep-alive. When that renewal adopted
    a pair another sharer saved which is itself due, the adopted pair is renewed once more. So
    one call makes at most two ``renew`` calls, and at most one refresh: the first sent none
    when the second is made.

    A keep-alive renewal whose refresh Robinhood answered 429 or 503, or whose connection was
    never made, left the pair as it was. ``renew`` then holds that pair off from the
    keep-alive, before it releases the lock, for the ``RetryLaterError``'s ``retry_after`` or
    ``KEEP_ALIVE_RETRY_SECONDS``, whichever is longer. When the current session is not stale,
    the request goes ahead with its access token and a WARNING names the status or the
    connection failure and the wait; no call in the wait sends the keep-alive's refresh, the
    calls that were already waiting for the lock included. The hold ends when the pair
    changes, and doesn't hold off a renewal of a stale session or on a 401. A stale session
    raises the failure instead.

    Args:
        state: The state of the client whose request it is.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: Robinhood answered the refresh 429 or 503 and the session is stale;
            nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent, and
            the session is stale; nothing changed.
    """
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None:
        return
    if _stale(state, current):
        yield from renew(state, current.record, "before_request")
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
        RetryLaterError: Robinhood answered the refresh 429 or 503; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
    """
    current = state.get(SessionState).current
    if current is not None and refused.headers.get(AUTHORIZATION) == current.record.authorization():
        yield from renew(state, current.record, "after_unauthorized")


def _keep_alive_wanted(sessions: SessionState, record: SessionRecord, now: float) -> bool:
    return not _held(sessions, record, now) and keep_alive_due(record, sessions.keep_alive_age, now)


def _held(sessions: SessionState, record: SessionRecord, now: float) -> bool:
    hold = sessions.keep_alive_hold
    return hold is not None and hold.pair.same_pair(record) and now < hold.until


def _pair_kept(error: RequestFailedError) -> tuple[str, float] | None:
    """For a refresh failure that left the pair as it was, its kind and the keep-alive's wait.

    Returns:
        The kind, for the record, and the seconds to wait before trying again, never less
        than ``KEEP_ALIVE_RETRY_SECONDS``; ``None`` for any other failure.
    """
    # A 502 or 504 counts as any other failure, unlike a 429 or 503: a gateway answers it after
    # forwarding the refresh, which may have reached Robinhood and rotated the pair.
    if isinstance(error, RetryLaterError):
        # A Retry-After of 0, or a date already past, would make the keep-alive due again
        # on the next call.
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
        trigger: Who renews, for the records, such as ``"login"``; ``KEEP_ALIVE_TRIGGER``
            also sets and honours the keep-alive's hold.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: Robinhood answered the refresh 429 or 503; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
    """
    sessions = state.get(SessionState)
    settings = sessions.settings
    handle: LockHandle
    if settings.store_session:
        handle = yield from locked(settings.session_file)
    else:
        handle = yield from lock(sessions.private_lock_name)
    try:
        yield from _renew_held(state, stale, trigger)
    finally:
        handle.release()


def _renew_held(state: ClientState, stale: SessionRecord, trigger: str) -> Routine[None]:
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None or not current.record.same_pair(stale):
        return
    settings = sessions.settings
    if settings.store_session:
        found = yield from load(settings.session_file)
        if found is not None and _adoptable(found, stale, current.synced):
            if not _same_account(current.record.username, found.username):
                raise SessionUsernameMismatchError(settings.session_file)
            adopted = replace(current, record=found, dead=None, synced=found)
            if replace_current(state, current, adopted):
                logger.info(ADOPTED, trigger, settings.session_file)
            return
    if current.dead is not None and current.dead.same_pair(stale):
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    if stale.refresh_token is None or stale.device_token is None:
        _mark_dead(state, current, stale)
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    keep_alive = trigger == KEEP_ALIVE_TRIGGER
    # A caller that passed ``before_request``'s check while another's keep-alive refresh was
    # in flight finds that refresh's hold here.
    if keep_alive and _held(sessions, stale, state.clock.now()):
        return
    try:
        renewed = yield from _refresh(state, stale, current)
    except RequestFailedError as error:
        kept = _pair_kept(error)
        if keep_alive and kept is not None:
            # Set under the lock, so the next caller waiting for it sees the hold.
            sessions.keep_alive_hold = KeepAliveHold(stale, state.clock.now() + kept[1])
        raise
    rotated = replace(current, record=renewed, dead=None)
    replace_current(state, current, rotated)
    logger.info(ROTATED, trigger)
    if not settings.store_session:
        return
    try:
        yield from save(settings.session_file, renewed)
    except OSError as error:
        logger.warning(SAVE_FAILED, settings.session_file, failure_reason(error))
        return
    replace_current(state, rotated, replace(rotated, synced=renewed))


def _adoptable(found: SessionRecord, stale: SessionRecord, synced: SessionRecord | None) -> bool:
    return synced is not None and not found.same_pair(stale) and not found.same_pair(synced)


def _same_account(own: str | None, found: str | None) -> bool:
    """Whether a client whose session records ``own`` may adopt a pair recorded for ``found``.

    A client that knows no username (a token login's) adopts any pair; one that knows its
    username adopts only a pair recorded for the same username.
    """
    if not own:
        return True
    return found is not None and same_username(own, found)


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
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE) from failure
    raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)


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
