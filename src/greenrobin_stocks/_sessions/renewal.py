"""Session renewal: the one routine that sends the refresh grant, single-flight however shared.

Every trigger (``login``'s refused point, the session hook's two calls, the keep-alive inside
the first of them, and the public refresh) calls ``renew`` with the record it found stale; the
trigger decides whether to renew, and ``renew`` decides how. Under the session file's locks
(storing off: a lock name of the client's own), its rules apply in this order:

1. *Superseded.* The client's current pair differs from ``stale``: another user of this client
   renewed, so there is nothing to do.
2. *Adopted.* Storing on, the file holds a usable pair other than ``stale`` and other than the
   one it held when the client last read or wrote it (``Session.synced``): another sharer saved
   it since, so the client adopts that pair, sending nothing. A client with no synced pair (its
   login's save failed) adopts nothing: no sharer can have rotated a pair it never saved, so the
   file holds an older pair or another login's. A client whose session records a username adopts
   only a pair recorded for the same username, compared as the login compares them; any other
   pair raises ``SessionUsernameMismatchError``, nothing changed.
3. *Failed before.* ``stale`` is the pair a renewal already failed to refresh:
   ``FullLoginRequiredError``, nothing sent.
4. *Unrenewable.* ``stale`` has no refresh token or no device token: it is marked dead, and the
   same.
5. *Held off.* ``stale`` is held off (``SessionState.renewal_hold``) after a refresh of it that
   left the pair (the *Refresh* rule sets the hold), until the hold's time passes or the
   client's pair changes. A hold set by a 429 or 503 holds off each of the session hook's
   renewals (the keep-alive, before the request and after a 401); one set by a connection
   failure, only the keep-alive. A held keep-alive has nothing to do; the others raise
   ``RetryLaterError`` for the refresh, nothing sent, ``status`` and ``body`` ``None`` and
   ``retry_after`` the time left. ``login`` and ``refresh_token`` are the caller asking for a
   refresh, so they are never held off: they send it, and the pair it brings ends the hold.
6. *Refresh.* The refresh, sent once and never again, unless a cancellation or
   ``KeyboardInterrupt`` ends the send before the answer: ``stale`` is then left live, and a
   later renewal sends it again. Robinhood's new pair, stamped with the time its answer
   arrived, is adopted and saved to the file, a save that succeeds making it the synced pair;
   a 429 or 503 raises ``RetryLaterError``, and a failure before the connection was made
   raises the request path's exception (``unsent``), each with the session unchanged. Before the lock is released, so that the callers waiting for it
   see the hold, a 429 or 503 holds ``stale`` off, whichever trigger sent the refresh, and so
   does a connection failure of the keep-alive's refresh, for the ``retry_after`` of the
   ``RetryLaterError``, at least ``KEEP_ALIVE_RETRY_SECONDS`` and at most
   ``MAX_RENEWAL_HOLD_SECONDS``. Any other failure, or an answer without a new pair, marks
   ``stale`` dead and raises ``FullLoginRequiredError``.

A pair marked dead stays the current one: the client stays logged in and its header and file
are left as they are, so each later renewal of it raises without sending, until a login
replaces the session or the file holds a new pair (the *Adopted* rule).

A logout takes no lock, and a login takes it only to read and to save the file, so either
may replace the session while a renewal waits for the file or for Robinhood. The renewal then
adopts, marks and logs nothing (each change goes through
``SessionState.replace_current``), so it never brings back a session the client has left;
storing on, it still saves a pair Robinhood rotated to, since the file's pair no longer works.

The refresh is sent unhooked: the session hook would call ``renew``, whose named lock isn't
re-entrant. It is sent without the session's ``Authorization``: a refresh grant needs no bearer,
and one carrying a bearer Robinhood had just answered 401 failed live on 2026-12-01, where the
same refresh token sent with none was accepted.

``renew`` returns what it did (``RenewalOutcome``) with the session it left current, read under
the lock, so a caller decides from the value rather than reading the session again.
``renew_then_again`` is the one place a caller renews a second time: the keep-alive and the
public refresh each pass their rule for the pair the first renewal left.

The session hook's two calls are ``before_request``, which renews a session that is stale, as
its docstring defines it, or due for the keep-alive; and ``after_unauthorized``, which, when a
request carrying the current pair is answered 401, marks that pair refused
(``SessionState.mark_refused``) and renews once. The mark makes the pair stale, so whether that
renewal succeeds, fails or is held off, the next request renews before it is sent, under the
*Held off* rule, rather than send a token Robinhood refused. Each call reads the current session
once, without a lock, and ``renew`` checks it again under the lock.

Records go to this module's logger; the authentication guide's "Log records" section
(``docs/authentication.md``) lists them.
"""

import logging
from collections.abc import Callable
from typing import Final, assert_never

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
from greenrobin_stocks._sessions.errors import FullLoginRequiredError
from greenrobin_stocks._sessions.keepalive import keep_alive_due
from greenrobin_stocks._sessions.locking import HeldFile, locked
from greenrobin_stocks._sessions.record import SessionRecord, TokenAnswer
from greenrobin_stocks._sessions.state import (
    AUTHORIZATION,
    ConnectionFailed,
    HoldKind,
    OutcomeKind,
    RenewalHold,
    RenewalOutcome,
    Session,
    SessionState,
    StatusAnswered,
    Trigger,
    require_may_use,
)
from greenrobin_stocks._sessions.store import load, save, save_failure

logger = logging.getLogger(__name__)

# How long before the end of its ``expires_in`` a token counts as expired, in seconds.
RENEW_MARGIN_SECONDS: Final = 60
# The least a pair is held off (the module docstring's *Refresh* rule). A minute is little
# beside a keep-alive age of hours, yet a client calling in a loop then sends the failing
# endpoint one refresh a minute rather than one before every call.
KEEP_ALIVE_RETRY_SECONDS: Final = 60
# The most a pair is held off, whatever ``Retry-After`` asks: a client isn't stopped from
# renewing for hours by one answer, as ``MAX_RETRY_WAIT`` bounds the retry waits of a GET.
MAX_RENEWAL_HOLD_SECONDS: Final = 900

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

    A session is stale when its pair is dead or marked refused (``after_unauthorized``), it has
    no access token, or its token is within ``RENEW_MARGIN_SECONDS`` of the end of its
    ``expires_in``; one that records no ``expires_in`` is never stale by the clock. A session
    that isn't stale but is due by the client's keep-alive age (``keep_alive_due``) is renewed
    for the keep-alive, and a due pair that renewal adopts from the file is renewed once more.

    A keep-alive renewal whose refresh is answered 429 or 503, or never connects, doesn't stop
    the request: it goes ahead with the current access token, a WARNING names the failure and
    the wait, and the pair is held off (the module docstring's *Held off* and *Refresh* rules).

    It raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list. Apart from
    that, a keep-alive renewal's ``RetryLaterError``, or its ``RequestFailedError`` for a
    connection never made, is raised only when the session is stale by then; its ``OSError``
    is raised though the access token still works.

    Args:
        state: The state of the client whose request it is.
    """
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None:
        return
    if _stale(state, current):
        yield from renew(state, current.record, Trigger.BEFORE_REQUEST)
        return
    now = state.clock.now()
    if not _keep_alive_wanted(sessions, current.record, now):
        return
    try:
        yield from renew_then_again(
            state,
            current.record,
            Trigger.KEEP_ALIVE,
            lambda record: _keep_alive_wanted(sessions, record, now),
        )
    except RequestFailedError as error:
        kept = _pair_kept(error)
        # Judged again now: the failed renewal took time, and may have adopted another pair.
        latest = sessions.current
        if kept is None or latest is None or _stale(state, latest):
            raise
        logger.warning(KEEP_ALIVE_FAILED, _failure_text(kept[0]), kept[1])


def after_unauthorized(state: ClientState, refused: httpx2.Request) -> Routine[None]:
    """The session hook's call on a 401: mark the pair the refused request carried, and renew it.

    The mark (``SessionState.mark_refused``) is set before the renewal, so a renewal that fails
    or is held off leaves the pair stale for the next request's ``before_request``. A request
    that carried another ``Authorization`` than the current session gives was sent with an
    older pair, which the client has already moved on from: nothing to mark or renew, and the
    resend carries the current one.

    It raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list. What the
    renewal did needs no decision here: the request path's resend carries the client's current
    ``Authorization`` whatever it is.

    Args:
        state: The state of the client whose request it is.
        refused: The request that was answered 401, with the ``Authorization`` it was sent with.
    """
    sessions = state.get(SessionState)
    current = sessions.current
    if current is not None and refused.headers.get(AUTHORIZATION) == current.record.authorization():
        sessions.mark_refused(current.record)
        yield from renew(state, current.record, Trigger.AFTER_UNAUTHORIZED)


def _keep_alive_wanted(sessions: SessionState, record: SessionRecord, now: float) -> bool:
    held = _held(sessions, record, now, Trigger.KEEP_ALIVE)
    return held is None and keep_alive_due(record, sessions.keep_alive_age, now)


def _held(
    sessions: SessionState, record: SessionRecord, now: float, trigger: Trigger
) -> RenewalHold | None:
    """The hold on ``trigger``'s renewal of ``record`` at ``now``, or ``None``."""
    hold = sessions.renewal_hold
    if hold is None or not hold.pair.same_pair(record) or now >= hold.until:
        return None
    return hold if _holds_off(hold.kind, trigger) else None


def _holds_off(kind: HoldKind, trigger: Trigger) -> bool:
    """Whether a hold of ``kind`` holds off ``trigger``'s renewal, by the *Held off* rule."""
    match trigger:
        case Trigger.LOGIN | Trigger.REFRESH_TOKEN:
            return False
        case Trigger.KEEP_ALIVE:
            return True
        case Trigger.BEFORE_REQUEST | Trigger.AFTER_UNAUTHORIZED:
            match kind:
                case StatusAnswered():
                    return True
                case ConnectionFailed():
                    return False
                case _:
                    assert_never(kind)
        case _:
            assert_never(trigger)


def _failure_text(kind: HoldKind) -> str:
    """How the refresh failed, for the records."""
    match kind:
        case StatusAnswered(status=status):
            return f"status {status}"
        case ConnectionFailed():
            return "connection failure"
        case _:
            assert_never(kind)


def _pair_kept(error: RequestFailedError) -> tuple[HoldKind, float] | None:
    """For a refresh failure that left the pair as it was, its kind and the pair's hold.

    Returns:
        The kind and the seconds to hold the pair off, at least ``KEEP_ALIVE_RETRY_SECONDS``
        and at most ``MAX_RENEWAL_HOLD_SECONDS``; ``None`` for any other failure.
    """
    # A 502 or 504 counts as any other failure, unlike a 429 or 503: a gateway answers it after
    # forwarding the refresh, which may have reached Robinhood and rotated the pair.
    if isinstance(error, RetryLaterError) and error.status is not None:
        # A Retry-After of 0, or a date already past, would let the next call send the refresh
        # again.
        wait = max(error.retry_after or 0.0, KEEP_ALIVE_RETRY_SECONDS)
        return StatusAnswered(error.status), min(wait, MAX_RENEWAL_HOLD_SECONDS)
    if unsent(error):
        return ConnectionFailed(), KEEP_ALIVE_RETRY_SECONDS
    return None


def _stale(state: ClientState, current: Session) -> bool:
    record = current.record
    if current.dead is not None or record.access_token is None:
        return True
    refused = state.get(SessionState).refused
    if refused is not None and refused.same_pair(record):
        return True
    if record.issued_at is None or record.expires_in is None:
        return False
    return state.clock.now() >= record.issued_at + record.expires_in - RENEW_MARGIN_SECONDS


def renew(state: ClientState, stale: SessionRecord, trigger: Trigger) -> Routine[RenewalOutcome]:
    """Renew the client's session, which the caller found stale, once however it is shared.

    The caller holds none of the session file's locks, and ``stale`` is the client's current
    record when the caller read it.

    Args:
        state: The client's state.
        stale: The record the caller found stale.
        trigger: Who renews, for the records; which triggers are held off is the module
            docstring's *Held off* rule.

    Returns:
        What it did, with the client's current session then: the renewed one (``ROTATED``),
        the adopted one (``ADOPTED``), the one another user of the client renewed or a login
        or logout left meanwhile (``SUPERSEDED``), or, for the keep-alive, ``stale``'s while
        it is held off (``HELD_OFF``).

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
    held: HeldFile | None = None
    handle: LockHandle
    if settings.store_session:
        handle = held = yield from locked(settings.session_file)
    else:
        handle = yield from lock(sessions.private_lock_name)
    try:
        kind = yield from _renew_locked(state, stale, trigger, held)
        return RenewalOutcome(kind, sessions.current)
    finally:
        handle.release()


def renew_then_again(
    state: ClientState,
    stale: SessionRecord,
    trigger: Trigger,
    again: Callable[[SessionRecord], bool],
) -> Routine[RenewalOutcome]:
    """Renew ``stale``, then once more the pair it left current, when the caller wants it.

    The pair left current may be one the renewal adopted from the file, or one another user of
    the client left meanwhile, that is older than the caller wants; ``again`` is the caller's
    rule for it. A renewal that leaves no session isn't followed by another. Either renewal
    raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list.

    Args:
        state: The client's state.
        stale: The record the caller found stale.
        trigger: Who renews, as for ``renew``.
        again: Given the record the first renewal left current, whether to renew it too.

    Returns:
        The last renewal's outcome.
    """
    outcome = yield from renew(state, stale, trigger)
    if outcome.session is None or not again(outcome.session.record):
        return outcome
    return (yield from renew(state, outcome.session.record, trigger))


def _renew_locked(
    state: ClientState, stale: SessionRecord, trigger: Trigger, held: HeldFile | None
) -> Routine[OutcomeKind]:
    """Renew under the locks; ``held`` is the session file's, or ``None`` with storing off."""
    sessions = state.get(SessionState)
    current = sessions.current
    if current is None or not current.record.same_pair(stale):
        return OutcomeKind.SUPERSEDED
    settings = sessions.settings
    if held is not None:
        found = yield from load(held)
        if found is not None and _adoptable(found, stale, current.synced):
            require_may_use(current.record.username, found.username, settings.session_file)
            if not state.get(SessionState).replace_current(state, current, current.adopted(found)):
                return OutcomeKind.SUPERSEDED
            logger.info(ADOPTED, trigger, settings.session_file)
            return OutcomeKind.ADOPTED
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
        if trigger is Trigger.KEEP_ALIVE:
            return OutcomeKind.HELD_OFF
        match hold.kind:
            case StatusAnswered(status=status):
                detail = f"not sent; the last refresh was answered {status}"
            case ConnectionFailed():
                detail = "not sent; the last refresh's connection failed"
            case _:
                assert_never(hold.kind)
        raise RetryLaterError(
            method="POST", url=wire.TOKEN_URL, detail=detail, retry_after=hold.until - now
        )
    try:
        renewed = yield from _refresh(state, stale, current)
    except RequestFailedError as error:
        _hold_off(state, stale, error, trigger)
        raise
    return (yield from _take_refreshed(state, current, renewed, trigger, held))


def _take_refreshed(
    state: ClientState,
    current: Session,
    renewed: SessionRecord,
    trigger: Trigger,
    held: HeldFile | None,
) -> Routine[OutcomeKind]:
    """Make ``renewed`` current unless a login or logout replaced ``current``.

    Called under the lock, after the refresh. With storing on, ``renewed`` is saved either way,
    as the module docstring says.

    Returns:
        ``ROTATED`` while the rotated session is still the client's, else ``SUPERSEDED``.
    """
    rotated = current.rotated(renewed)
    kept = state.get(SessionState).replace_current(state, current, rotated)
    if kept:
        logger.info(ROTATED, trigger)
    if held is not None:
        reason = yield from save_failure(save(held, renewed))
        if reason is not None:
            logger.warning(SAVE_FAILED, held.path, reason)
        else:
            kept = state.get(SessionState).replace_current(state, rotated, rotated.saved())
    return OutcomeKind.ROTATED if kept else OutcomeKind.SUPERSEDED


def _hold_off(
    state: ClientState, stale: SessionRecord, error: RequestFailedError, trigger: Trigger
) -> None:
    """Hold ``stale`` off after ``trigger``'s refresh of it failed with ``error``, if it should.

    Called under the lock, as the module docstring's *Refresh* rule says.
    """
    kept = _pair_kept(error)
    if kept is None:
        return
    kind, wait = kept
    if trigger is Trigger.KEEP_ALIVE or isinstance(kind, StatusAnswered):
        hold = RenewalHold(stale, state.clock.now() + wait, kind)
        state.get(SessionState).hold_renewal(hold)


def _adoptable(found: SessionRecord, stale: SessionRecord, synced: SessionRecord | None) -> bool:
    return synced is not None and not found.same_pair(stale) and not found.same_pair(synced)


def _mark_dead(state: ClientState, current: Session, stale: SessionRecord) -> None:
    state.get(SessionState).replace_current(state, current, current.marked_dead(stale))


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
    failure: RequestFailedError | None = None
    renewed: SessionRecord | None = None
    try:
        answer = yield from request(
            state, "POST", wire.TOKEN_URL, json=body, hooked=False, authorized=False
        )
    except RetryLaterError:
        raise
    except RequestFailedError as error:
        if unsent(error):
            raise
        failure = error
    else:
        renewed = _renewed_record(answer, stale, state.clock.now())
    if renewed is not None:
        return renewed
    _mark_dead(state, current, stale)
    if failure is not None:
        raise FullLoginRequiredError() from failure
    raise FullLoginRequiredError()


def _renewed_record(
    answer: JSONValue, stale: SessionRecord, issued_at: float
) -> SessionRecord | None:
    """The record a refresh answer gives, ``stale``'s token type where it names none.

    Returns:
        The record; ``None`` when the answer lacks either token of the new pair.
    """
    fields = TokenAnswer.read(answer)
    if fields.access_token is None or fields.refresh_token is None:
        return None
    return fields.record(
        token_type=fields.token_type or stale.token_type,
        device_token=stale.device_token,
        issued_at=issued_at,
        username=stale.username,
    )
