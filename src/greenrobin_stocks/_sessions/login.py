"""The login entries: the full, stored-session and token logins, their commit, logout and state.

Every login that passes its argument checks first ends the client's current login, so a
failure at any later point leaves it logged out with nothing saved. A login that succeeds ends
with one commit: save the session (storing on, unless it came from the file), make it current
with its ``Authorization``, set the login flag and install the session hook. A stored session
that ``renew`` renewed at the refused point is already current and saved, so only the last two
steps remain.

Logins on one client take turns: each holds the client's login lock
(``SessionState.login_lock_name``) from ending the current login to its commit, so no other
login changes the client's session meanwhile. The refused point relies on it: it logs the
client in with the session ``renew`` left current.

With storing on, ``login`` first reads the session file, under the username rule below. A
file with an access token is checked with one read carrying it: accepted, the client is
logged in from the stored session; refused 401, or a file with no access token, goes to the
refused point, which renews the stored session first and runs a full login with the file's
device token only when it can't be renewed; any other failure raises, the client logged out
and the file kept. With storing off, ``login`` touches neither the session file nor its lock
file: it is a full login.

The username rule, which this module owns: a full login records its username in the session
file, and ``login`` raises ``SessionUsernameMismatchError``, leaving the file as it is, at each
check below. Usernames match ignoring case and leading or trailing spaces
(``state.same_username``).

- A given username, before anything is sent: the file records another username, or none
  (``state.may_use``), since a file that records none says nothing of whose session it is.
- A username typed at the prompt, asked for only on the way to a full login, before the
  password is asked and the login posted: the file records another username.
- The full login's save, which reads the file again under its lock because the login can
  wait minutes for its approval: the file now records another username, saved since the
  login read it. The client is left logged out, the new session dropped.

The prompt and save checks refuse only another username's file: each guards a full login that
replaces the file with a session recording its username, so a file that records none is
replaced. A renewal adopting a sharer's pair compares usernames as the given-username check
does (the *Adopted* rule of ``renewal``'s module docstring).

The token login builds the session from the tokens the caller holds and sends nothing.

The full login posts the credentials to the token endpoint, with no ``Authorization`` from the
session or the httpx2 client's default headers. A 403 naming a verification workflow runs the
verification, then the re-login: post the login again after each of ``RELOGIN_WAITS``, the
next only while Robinhood answers it "still processing". Every request goes through the
request path, unhooked; a failure propagates as it raised. Each decision on a refusal is taken
in its ``except`` clause and acted on after the ``try``, so the slot's own exceptions chain
nothing.

Records go to this module's logger; the authentication guide's "Log records" section
(``docs/authentication.md``) lists them.
"""

import getpass
import logging
import secrets
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final

from greenrobin_stocks._core import ClientState, Routine, blocking, lock, wait
from greenrobin_stocks._request import (
    NO_SESSION_HOOK,
    JSONValue,
    RequestRefusedError,
    UnexpectedResponseError,
    install_session_hook,
    request,
)
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._sessions import renewal, wire
from greenrobin_stocks._sessions.errors import FullLoginRequiredError, VerificationTimeoutError
from greenrobin_stocks._sessions.hook import SessionHookImpl
from greenrobin_stocks._sessions.locking import locked
from greenrobin_stocks._sessions.record import SessionRecord, TokenAnswer, text
from greenrobin_stocks._sessions.state import (
    LoginKind,
    LoginState,
    OutcomeKind,
    Session,
    SessionState,
    require_may_use,
    require_no_other_username,
)
from greenrobin_stocks._sessions.store import load, save, save_failure
from greenrobin_stocks._sessions.verification import run_verification

logger = logging.getLogger(__name__)

# The pause before each re-login, in seconds: the first, then after each "still processing".
RELOGIN_WAITS: Final = (3.0, 2.0, 4.0)
RELOGIN_STEP: Final = "re-login"
# Robinhood's workflow status for a verification it hasn't finished processing.
STILL_PROCESSING: Final = "workflow_status_internal_pending"
VERIFICATION_REFUSED: Final = 403
# The stored-session check's answer to a token Robinhood no longer accepts.
TOKEN_REFUSED: Final = 401
# The token type Robinhood's login answers carry, the token login's default.
BEARER: Final = "Bearer"

NO_CAPTCHA: Final = "No CAPTCHA token given: Robinhood may refuse the login"
SAVE_FAILED: Final = "The session could not be saved to %s (%s); the client is logged in"
# What a stored session's renewal at the refused point did when it renewed it.
RENEWED: Final = frozenset({OutcomeKind.ROTATED, OutcomeKind.ADOPTED})
USERNAME_FILE_REPLACED: Final = (
    "login_with_tokens replaced the session file %s, which recorded a username: the clients "
    "logged in with that username and sharing the file raise SessionUsernameMismatchError at "
    "their next renewal"
)


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginOptions:
    """The arguments of one ``login`` call.

    Attributes:
        username: The username, or ``None`` to ask for it.
        password: The password, or ``None`` to ask for it without echo.
        gr_token: A CAPTCHA token, or ``None``.
        force_sms: Whether to ask for the verification by SMS.
    """

    # The username is kept out of the repr as the password is: it is half of the credentials.
    username: str | None = field(repr=False)
    password: str | None = field(repr=False)
    gr_token: str | None = field(repr=False)
    force_sms: bool


@dataclass(frozen=True, slots=True)
class Refusal:
    """A 403 to a login request, with the verification workflow its body names, if any."""

    error: RequestRefusedError
    workflow_id: str | None
    workflow_status: str | None


def new_device_token() -> str:
    """Return a new random device token, in the 8-4-4-4-12 hexadecimal layout 3.4.16 used.

    Robinhood documents no layout, so 3.4.16's is the one known to work.
    """
    return str(uuid.UUID(bytes=secrets.token_bytes(16)))


def end_login(state: ClientState) -> None:
    """End the client's current login: the no-op hook, logged out, no authorization or session."""
    install_session_hook(state, NO_SESSION_HOOK)
    state.set_logged_in(False)
    state.get(SessionState).make_current(state, None)


def login_state(state: ClientState) -> LoginState:
    """Return the client's login state; a login the slot didn't make has no kind or file."""
    current = state.get(SessionState).current
    if not state.logged_in or current is None:
        return LoginState(logged_in=state.logged_in, kind=None, session_file=None)
    return LoginState(logged_in=True, kind=current.kind, session_file=current.session_file)


def run_login(state: ClientState, options: LoginOptions) -> Routine[None]:
    """Log the client in: from the stored session, or by a full login.

    A stored session's renewal raises what ``renew`` raises (``renew``'s ``Raises:`` section
    is the list) but ``FullLoginRequiredError``, which leads to the full login; so a
    ``RetryLaterError`` for its refresh ends the login with no full login, the file kept. The
    login's own failures are below.

    Args:
        state: The client's state.
        options: The ``login`` call's arguments.

    Raises:
        TypeError: ``username``, ``password`` or ``gr_token`` is not a ``str`` or ``None``, or
            ``force_sms`` is not a ``bool``; the message names it. Raised before the login
            lock is taken, so the client's login and the session file are as they were.
        RequestFailedError: A request failed, as the request path raised it.
        VerificationTimeoutError: A step of the verification ran out of time.
        UnexpectedResponseError: An answer the login can't use.
        SessionUsernameMismatchError: The session file isn't the login's username's, by
            the username rule in this module's docstring; the file is left as it is.
        OSError: With ``store_session`` on, the session file, its lock file or their directory
            can't be read, created or locked, before Robinhood issues or rotates any token.
        EOFError: Standard input ended while a prompt waited for its answer.
    """
    _check_options(options)
    yield from _in_turn(state, _run_login(state, options))


def _check_options(options: LoginOptions) -> None:
    """Refuse an argument of a type ``login`` doesn't take, naming it."""
    _str_or_none("username", options.username)
    _str_or_none("password", options.password)
    _str_or_none("gr_token", options.gr_token)
    _bool("force_sms", options.force_sms)


def _in_turn(state: ClientState, login: Routine[None]) -> Routine[None]:
    """Run ``login`` once no other login of the client runs, as the module docstring says."""
    handle = yield from lock(state.get(SessionState).login_lock_name)
    try:
        yield from login
    finally:
        handle.release()


def _run_login(state: ClientState, options: LoginOptions) -> Routine[None]:
    end_login(state)
    settings = state.get(SessionState).settings
    record: SessionRecord | None = None
    try:
        if settings.store_session:
            record = yield from _load_stored(settings.session_file)
        if record is not None:
            require_may_use(options.username, record.username, settings.session_file)
        if record is None:
            yield from _full_login(
                state, options, device_token=new_device_token(), recorded_username=None
            )
        elif record.access_token is None:
            yield from _refused(state, options, record)
        else:
            yield from _stored_login(state, options, record)
    except BaseException:
        # The stored session may be current, not logged in: a failed login leaves none.
        end_login(state)
        raise


def _load_stored(path: Path) -> Routine[SessionRecord | None]:
    held = yield from locked(path)
    try:
        return (yield from load(held))
    finally:
        held.release()


def _stored_login(
    state: ClientState, options: LoginOptions, record: SessionRecord
) -> Routine[None]:
    """Log in from a stored record with an access token, once one read accepts that token."""
    session_file = state.get(SessionState).settings.session_file
    state.get(SessionState).make_current(state, Session.from_file(record, session_file))
    accepted = yield from _check(state)
    if not accepted:
        yield from _refused(state, options, record)
        return
    yield from _commit(state, record, LoginKind.STORED_SESSION)


def _check(state: ClientState) -> Routine[bool]:
    """Send the check read: True when accepted, False when refused 401; other failures raise."""
    try:
        yield from request(state, "GET", wire.CHECK_URL, params=wire.CHECK_PARAMS, hooked=False)
    except RequestRefusedError as refused:
        if refused.status != TOKEN_REFUSED:
            raise
        return False
    return True


def _refused(state: ClientState, options: LoginOptions, record: SessionRecord) -> Routine[None]:
    """Renew a stored session whose token was refused, else do a full login with its device token.

    The record is made current first, not logged in, because ``renew`` renews only the current
    session; it takes the client's ``scope`` and ``expires_in``, which the refresh sends. The
    client is logged in when the renewal rotated or adopted a pair, which it left current; it
    can't be renewed, or left no renewed session (no other login or renewal runs meanwhile,
    so this only guards the rule), and the full login follows.
    """
    settings = state.get(SessionState).settings
    stored = replace(record, scope=settings.scope, expires_in=settings.expires_in)
    state.get(SessionState).make_current(state, Session.from_file(stored, settings.session_file))
    try:
        outcome = yield from renewal.renew(state, stored, renewal.Trigger.LOGIN)
    except FullLoginRequiredError:
        outcome = None
    if outcome is not None and outcome.kind in RENEWED:
        _log_in(state)
        return
    end_login(state)
    yield from _full_login(
        state,
        options,
        device_token=record.device_token or new_device_token(),
        recorded_username=record.username,
    )


def token_login(
    state: ClientState,
    *,
    access_token: object,
    refresh_token: object,
    device_token: object,
    token_type: object,
) -> Routine[None]:
    """Log the client in from tokens the caller holds; it sends nothing.

    Every argument is checked before the client's current login ends. ``None`` and ``""``
    count as absent tokens.

    Args:
        state: The client's state.
        access_token: The access token, or ``None``.
        refresh_token: The refresh token, or ``None``.
        device_token: The device token the tokens were issued to, or ``None``.
        token_type: The tokens' type, a non-empty ``str``.

    Raises:
        TypeError: An argument has a type it doesn't accept; the message names it.
        ValueError: Neither token is given, or ``token_type`` is empty; the message names
            what is missing.
    """
    access = _caller_token("access_token", access_token)
    refresh = _caller_token("refresh_token", refresh_token)
    device = _caller_token("device_token", device_token)
    if not isinstance(token_type, str):
        msg = f"token_type must be a str, not {type(token_type).__name__}"
        raise TypeError(msg)
    if not token_type:
        msg = "token_type must not be empty"
        raise ValueError(msg)
    if access is None and refresh is None:
        msg = "login_with_tokens needs an access_token or a refresh_token; neither given"
        raise ValueError(msg)
    record = SessionRecord(
        token_type=token_type,
        access_token=access,
        refresh_token=refresh,
        device_token=device,
        # The caller's tokens were issued at a time the library doesn't know, to a username
        # it isn't told.
        issued_at=None,
        expires_in=None,
        scope=None,
        username=None,
    )
    yield from _in_turn(state, _token_commit(state, record))


def _token_commit(state: ClientState, record: SessionRecord) -> Routine[None]:
    end_login(state)
    yield from _commit(state, record, LoginKind.TOKEN)


def _caller_token(name: str, value: object) -> str | None:
    """Return a token argument as given, ``None`` for ``None`` or ``""``; other types raise."""
    return _str_or_none(name, value) or None


def _bool(name: str, value: object) -> bool:
    """Return ``value``, a ``bool``; another type, ``int`` included, raises ``TypeError``."""
    if isinstance(value, bool):
        return value
    msg = f"{name} must be a bool, not {type(value).__name__}"
    raise TypeError(msg)


def _str_or_none(name: str, value: object) -> str | None:
    """Return ``value``, a ``str`` or ``None``; another type raises ``TypeError`` naming ``name``."""
    if value is None or isinstance(value, str):
        return value
    msg = f"{name} must be a str or None, not {type(value).__name__}"
    raise TypeError(msg)


def _full_login(
    state: ClientState, options: LoginOptions, *, device_token: str, recorded_username: str | None
) -> Routine[None]:
    """Log in with the username and password, through the verification Robinhood asks for.

    Args:
        state: The client's state.
        options: The ``login`` call's arguments.
        device_token: The device token the tokens are issued to.
        recorded_username: The username the session file this login replaces records, or
            ``None``.
    """
    login_request = yield from _login_request(state, options, device_token, recorded_username)
    first = yield from _send_login(state, login_request.body())
    if isinstance(first, Refusal):
        if first.workflow_id is None:
            raise first.error
        yield from run_verification(state, device_token=device_token, workflow_id=first.workflow_id)
        answer = yield from _relogin(state, login_request.body())
    else:
        answer = first
    record = _token_record(
        answer,
        device_token=device_token,
        issued_at=state.clock.now(),
        username=login_request.username,
    )
    yield from _commit(state, record, LoginKind.FULL)


def _login_request(
    state: ClientState, options: LoginOptions, device_token: str, recorded_username: str | None
) -> Routine[wire.LoginRequest]:
    """Build the login request, asking on the terminal for what ``options`` leaves out.

    Raises:
        SessionUsernameMismatchError: The username typed at the prompt differs from
            ``recorded_username``; nothing was posted and the password wasn't asked.
    """
    settings = state.get(SessionState).settings
    # ``input`` and ``getpass.getpass`` are looked up when called, so a test's stand-ins answer.
    username = options.username or (yield from blocking(lambda: input("Robinhood username: ")))
    # The username rule's check of a typed username (module docstring); ``run_login`` checked
    # a given one.
    require_no_other_username(username, recorded_username, settings.session_file)
    password = options.password or (
        yield from blocking(lambda: getpass.getpass("Robinhood password: "))
    )
    if not options.gr_token:
        logger.warning(NO_CAPTCHA)
    return wire.LoginRequest(
        username=username,
        password=password,
        device_token=device_token,
        request_id=str(uuid.uuid4()),
        expires_in=settings.expires_in,
        scope=settings.scope,
        gr_token=options.gr_token,
        force_sms=options.force_sms,
    )


def _send_login(state: ClientState, body: JSONValue) -> Routine[Answer | Refusal]:
    """Post the login; return its answer, or its 403 with the workflow it names.

    Raises:
        RequestFailedError: Any failure but a 403, as the request path raised it.
    """
    refusal: Refusal | None = None
    try:
        return (
            yield from exchange(
                state,
                "POST",
                wire.TOKEN_URL,
                params=None,
                json=body,
                data=None,
                hooked=False,
                authorized=False,
            )
        )
    except RequestRefusedError as refused:
        if refused.status != VERIFICATION_REFUSED:
            raise
        refusal = _refusal(refused)
    return refusal


def _refusal(error: RequestRefusedError) -> Refusal:
    return Refusal(
        error,
        text(error.body, "verification_workflow", "id"),
        text(error.body, "verification_workflow", "workflow_status"),
    )


def _relogin(state: ClientState, body: JSONValue) -> Routine[Answer]:
    """Post the login again after a completed verification, under the re-login waits.

    Raises:
        VerificationTimeoutError: The last re-login was still processing.
        RequestFailedError: Another refusal or failure, as the request path raised it.
    """
    for seconds in RELOGIN_WAITS:
        yield from wait(seconds)
        answer = yield from _send_login(state, body)
        if not isinstance(answer, Refusal):
            return answer
        if answer.workflow_status != STILL_PROCESSING:
            raise answer.error
    raise VerificationTimeoutError(RELOGIN_STEP)


def _token_record(
    answer: Answer, *, device_token: str, issued_at: float, username: str
) -> SessionRecord:
    """Build the session record from Robinhood's token answer.

    ``expires_in`` and ``scope`` are taken when the answer holds them well typed, else absent.

    Raises:
        UnexpectedResponseError: The answer has no access token or token type; it names which.
    """
    fields = TokenAnswer.read(answer.value)
    if fields.access_token is None or fields.token_type is None:
        missing = "access_token" if fields.access_token is None else "token_type"
        raise UnexpectedResponseError(
            method="POST", url=wire.TOKEN_URL, status=answer.status, detail=f"no {missing}"
        )
    return fields.record(
        token_type=fields.token_type,
        device_token=device_token,
        issued_at=issued_at,
        username=username,
    )


def _commit(state: ClientState, record: SessionRecord, kind: LoginKind) -> Routine[None]:
    """End a login that succeeded: save, make the session current, set the flag, install the hook.

    With storing on, the record is saved unless it was read from the file
    (``LoginKind.STORED_SESSION``). A save that fails with ``OSError`` logs one WARNING naming
    the file and the reason; the commit goes on, with no synced pair, so no renewal adopts the
    file's.

    Args:
        state: The client's state.
        record: The session its login built, committed unchanged.
        kind: How the client logged in.

    Raises:
        SessionUsernameMismatchError: ``record`` records a username and the file now records
            another; nothing is saved or made current, and ``run_login`` ends the login.
    """
    settings = state.get(SessionState).settings
    session_file = settings.session_file
    if not settings.store_session:
        session = Session.unsynced(record, kind, None)
    elif kind is LoginKind.STORED_SESSION:
        session = Session.from_file(record, session_file)
    else:
        session = Session.unsynced(record, kind, session_file)
        reason = yield from save_failure(_save(session_file, record))
        if reason is None:
            session = session.saved()
        else:
            logger.warning(SAVE_FAILED, session_file, reason)
    state.get(SessionState).make_current(state, session)
    _log_in(state)


def _log_in(state: ClientState) -> None:
    """Log the client in with its current session: the login flag, then the session hook."""
    state.set_logged_in(True)
    install_session_hook(state, SessionHookImpl())


def _save(path: Path, record: SessionRecord) -> Routine[None]:
    """Save ``record`` to the session file under its lock.

    The file is read again under the lock for the username rule's save check (module
    docstring).

    Raises:
        SessionUsernameMismatchError: ``record`` records a username and the file now records
            another; the file is left as it is.
        OSError: The session file, its lock file or their directory can't be read, created,
            locked or written.
    """
    held = yield from locked(path)
    try:
        replaced = yield from load(held, quiet=True)
        _check_replaced(path, record, replaced)
        yield from save(held, record)
    finally:
        held.release()


def _check_replaced(path: Path, record: SessionRecord, replaced: SessionRecord | None) -> None:
    if replaced is None or replaced.username is None:
        return
    # Only a token login saves a record with no username.
    if record.username is None:
        logger.warning(USERNAME_FILE_REPLACED, path)
        return
    require_no_other_username(record.username, replaced.username, path)
