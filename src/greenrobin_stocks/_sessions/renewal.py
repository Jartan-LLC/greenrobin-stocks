"""Session renewal: the one routine that sends the refresh grant, single-flight however shared.

Every trigger (``login``'s refused point, the session hook's two calls, the keep-alive inside
the first of them, and the public refresh) calls ``renew`` with the record it found stale; the
trigger decides whether to renew, and ``renew`` decides how. Under the session file's locks
(storing off: a lock name of the client's own), in this order:

1. The client's current pair differs from ``stale``: another user of this client renewed, so
   there is nothing to do.
2. Storing on, the file holds a usable pair other than ``stale`` and the client's retired
   pair: another sharer renewed, so the client adopts that pair, sending nothing.
3. ``stale`` is the pair a renewal already failed to refresh: ``FullLoginRequiredError``,
   nothing sent.
4. ``stale`` has no refresh token or no device token: it is marked dead, and the same.
5. The refresh, sent once and never again. Robinhood's new pair is adopted, ``stale`` becomes
   the retired pair, and the file is saved; a 429 or 503 raises ``RetryLaterError``, and a
   failure before the connection was made raises the request path's exception (``unsent``),
   each with the session unchanged; any other failure, or an answer without a new pair,
   marks ``stale`` dead and raises ``FullLoginRequiredError``.

A pair marked dead stays the current one: the client stays logged in and its header and file
are left as they are, so each later renewal of it raises without sending, until a login
replaces the session or the file holds a new pair (step 2).

The refresh is sent unhooked: the session hook would call ``renew``, whose named lock isn't
re-entrant.

The session hook's two calls are ``before_request``, which renews a session whose pair is dead,
which has no access token, or whose token is within ``RENEW_MARGIN_SECONDS`` of the end of its
``expires_in``; and ``after_unauthorized``, which renews once when a request carrying the
current pair is answered 401. Each reads the current session once, without a lock, and
``renew`` checks it again under the lock.

Records go to this module's logger: an INFO when a renewal rotates the pair or
adopts the file's, and a WARNING when the renewed session can't be saved. None quotes a
token or the file's content.
"""

import logging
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
from greenrobin_stocks._sessions.errors import FULL_LOGIN_MESSAGE, FullLoginRequiredError
from greenrobin_stocks._sessions.keepalive import keep_alive_due
from greenrobin_stocks._sessions.state import (
    AUTHORIZATION,
    Session,
    SessionRecord,
    SessionState,
    lifetime,
    make_current,
    text,
)
from greenrobin_stocks._sessions.store import load, locked, save

logger = logging.getLogger(__name__)

# How long before the end of its ``expires_in`` a token counts as expired, in seconds.
RENEW_MARGIN_SECONDS: Final = 60
# The trigger the keep-alive's renewals name in the records.
KEEP_ALIVE_TRIGGER: Final = "keep_alive"

ROTATED: Final = "The session was renewed (%s): Robinhood rotated the pair"
ADOPTED: Final = "The session was renewed (%s) from the pair another sharer saved in %s"
SAVE_FAILED: Final = (
    "The renewed session could not be saved to %s; this client goes on with it, and other "
    "sharers of the file will need a full login"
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

    Args:
        state: The state of the client whose request it is.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        RetryLaterError: Robinhood answered the refresh 429 or 503; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
    """
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None:
        return
    if _stale(state, current):
        yield from renew(state, current.record, "before_request")
        return
    age = sessions.keep_alive_age
    now = state.clock.now()
    if not keep_alive_due(current.record, age, now):
        return
    yield from renew(state, current.record, KEEP_ALIVE_TRIGGER)
    adopted = sessions.current
    if adopted is not None and keep_alive_due(adopted.record, age, now):
        yield from renew(state, adopted.record, KEEP_ALIVE_TRIGGER)


def after_unauthorized(state: ClientState, request: httpx2.Request) -> Routine[None]:
    """The session hook's call on a 401: renew the session the refused request carried.

    A request that carried another ``Authorization`` than the current session gives was sent
    with an older pair, which the client has already moved on from: nothing to renew, and the
    resend carries the current one.

    Args:
        state: The state of the client whose request it is.
        request: The request that was answered 401, with the ``Authorization`` it was sent with.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
        RetryLaterError: Robinhood answered the refresh 429 or 503; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
    """
    current = state.get(SessionState).current
    if current is not None and request.headers.get(AUTHORIZATION) == current.record.authorization():
        yield from renew(state, current.record, "after_unauthorized")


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
    or adopted one, or the one another user of the client renewed meanwhile.

    Args:
        state: The client's state.
        stale: The record the caller found stale.
        trigger: Who renews, for the records only, such as ``"login"``.

    Raises:
        FullLoginRequiredError: The session can't be renewed.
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
        if found is not None and _adoptable(found, stale, current.retired):
            _adopt(state, current, found, retired=current.retired)
            logger.info(ADOPTED, trigger, settings.session_file)
            return
    if current.dead is not None and current.dead.same_pair(stale):
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    if stale.refresh_token is None or stale.device_token is None:
        _mark_dead(sessions, current, stale)
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    renewed = yield from _refresh(state, stale, current)
    _adopt(state, current, renewed, retired=stale)
    logger.info(ROTATED, trigger)
    if settings.store_session:
        try:
            yield from save(settings.session_file, renewed)
        except OSError:
            logger.warning(SAVE_FAILED, settings.session_file)


def _adoptable(found: SessionRecord, stale: SessionRecord, retired: SessionRecord | None) -> bool:
    return not found.same_pair(stale) and (retired is None or not found.same_pair(retired))


def _adopt(
    state: ClientState, current: Session, record: SessionRecord, *, retired: SessionRecord | None
) -> None:
    """Make ``record`` the session, as one new value with ``dead`` cleared."""
    make_current(
        state, Session(record, current.kind, current.session_file, dead=None, retired=retired)
    )


def _mark_dead(sessions: SessionState, current: Session, stale: SessionRecord) -> None:
    sessions.set_current(
        Session(
            current.record,
            current.kind,
            current.session_file,
            dead=stale,
            retired=current.retired,
        )
    )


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
    _mark_dead(sessions, current, stale)
    if failure is not None:
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE) from failure
    raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)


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
    )
