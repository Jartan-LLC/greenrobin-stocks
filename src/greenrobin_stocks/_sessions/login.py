"""The login entries: the full, stored-session and token logins, their commit, logout and state.

Every login first ends the client's current login, so a failure at any point leaves it
logged out with nothing saved, and a login that succeeds ends with one commit: save the
session (storing on), set ``Authorization``, set the current session and the login flag,
and install the session hook.

With storing on, ``login`` first reads the session file. A file with an access token is
checked with one read carrying it: accepted, the client is logged in from the stored session;
refused 401, or a file with no access token, goes to the refused point, which renews the
stored session first and runs a full login with the file's device token only when it can't be
renewed; any other failure raises, the client logged out and the file kept.

The token login builds the session from the tokens the caller holds and sends nothing.

The full login posts the credentials to the token endpoint. A 403 naming a verification
workflow runs the verification, then the re-login: wait 3 s and post the login again; while
Robinhood answers it "still processing", wait 2 s, then 4 s, three re-logins at most. Every
request goes through the request path, unhooked; a failure propagates as it raised. Each
decision on a refusal is taken in its ``except`` clause and acted on after the ``try``, so
the slot's own exceptions chain nothing.

Records go to this module's logger: a WARNING when no CAPTCHA token is given, and one when
the session can't be saved. None quotes a credential or the file's content.
"""

import getpass
import logging
import secrets
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, cast

import httpx2

from greenrobin_stocks._core import ClientState, Routine, blocking, set_logged_in, wait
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
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import (
    LoginKind,
    LoginState,
    Session,
    SessionRecord,
    SessionState,
)
from greenrobin_stocks._sessions.store import delete, load, locked, save
from greenrobin_stocks._sessions.verification import run_verification

logger = logging.getLogger(__name__)

AUTHORIZATION: Final = "Authorization"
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
SAVE_FAILED: Final = "The session could not be saved to %s; the client is logged in"


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginOptions:
    """The arguments of one ``login`` call.

    Attributes:
        username: The username, or ``None`` to ask for it.
        password: The password, or ``None`` to ask for it without echo.
        gr_token: A CAPTCHA token, or ``None``.
        force_sms: Whether to ask for the verification by SMS.
    """

    username: str | None
    password: str | None
    gr_token: str | None
    force_sms: bool


@dataclass(frozen=True, slots=True)
class Refusal:
    """A 403 to a login request, with the verification workflow its body names, if any."""

    error: RequestRefusedError
    workflow_id: str | None
    workflow_status: str | None


class SessionHookImpl:
    """The session hook a login installs: each call is the renewal module's of the same name."""

    def before_request(self, state: ClientState) -> Routine[None]:
        """Run before each send of a hooked request.

        Args:
            state: The state of the client whose request it is.
        """
        return renewal.before_request(state)

    def after_unauthorized(self, state: ClientState, request: httpx2.Request) -> Routine[None]:
        """Run once when a hooked request is answered 401.

        Args:
            state: The state of the client whose request it is.
            request: The request that was answered 401.
        """
        return renewal.after_unauthorized(state, request)


def new_device_token() -> str:
    """Return a new random device token, in the 8-4-4-4-12 hexadecimal layout 3.4.16 uses."""
    return str(uuid.UUID(bytes=secrets.token_bytes(16)))


def end_login(state: ClientState) -> None:
    """End the client's current login: the no-op hook, logged out, no authorization or session.

    Args:
        state: The client's state.
    """
    install_session_hook(state, NO_SESSION_HOOK)
    set_logged_in(state, False)
    state.remove_header(AUTHORIZATION)
    state.get(SessionState).set_current(None)


def login_state(state: ClientState) -> LoginState:
    """Return the client's login state; a login the slot didn't make has no kind or file.

    Args:
        state: The client's state.

    Returns:
        The login state.
    """
    current = state.get(SessionState).current
    if not state.logged_in or current is None:
        return LoginState(logged_in=state.logged_in, kind=None, session_file=None)
    return LoginState(logged_in=True, kind=current.kind, session_file=current.session_file)


def run_login(state: ClientState, options: LoginOptions) -> Routine[None]:
    """Log the client in: from the stored session, or by a full login.

    Args:
        state: The client's state.
        options: The ``login`` call's arguments.

    Raises:
        RequestFailedError: A request failed, as the request path raised it.
        VerificationTimeoutError: A step of the verification ran out of time.
        UnexpectedResponseError: An answer the login can't use.
    """
    end_login(state)
    settings = state.get(SessionState).settings
    if not settings.store_session:
        yield from _delete_stored(settings.session_file)
        yield from full_login(state, options, device_token=new_device_token())
        return
    record = yield from _load_stored(settings.session_file)
    if record is None:
        yield from full_login(state, options, device_token=new_device_token())
        return
    if record.access_token is None:
        yield from _refused(state, options, record)
        return
    yield from _stored_login(state, options, record)


def _load_stored(path: Path) -> Routine[SessionRecord | None]:
    handle = yield from locked(path)
    try:
        return (yield from load(path))
    finally:
        handle.release()


def _delete_stored(path: Path) -> Routine[None]:
    # No directory, no file: the lock would create the directory for nothing.
    exists = yield from blocking(path.parent.is_dir)
    if not exists:
        return
    handle = yield from locked(path)
    try:
        yield from delete(path)
    finally:
        handle.release()


def _stored_login(
    state: ClientState, options: LoginOptions, record: SessionRecord
) -> Routine[None]:
    """Log in from a stored record with an access token, once one read accepts that token."""
    sessions = state.get(SessionState)
    state.set_header(AUTHORIZATION, f"{record.token_type} {record.access_token}")
    sessions.set_current(Session(record, LoginKind.STORED_SESSION, sessions.settings.session_file))
    try:
        accepted = yield from _check(state)
    except BaseException:
        state.remove_header(AUTHORIZATION)
        sessions.set_current(None)
        raise
    if not accepted:
        yield from _refused(state, options, record)
        return
    yield from commit(state, record, LoginKind.STORED_SESSION, save_record=False)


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
    """The refused point: renew the stored session, else a full login with its device token.

    The file's record becomes the current session first, not logged in and with no hook, so
    ``renew`` finds it current; it carries the client's ``scope`` and ``expires_in``, which
    the refresh sends. Renewed or adopted, the client is logged in from the stored session
    with the session ``renew`` left, which keeps its retired pair, and ``renew`` saved the
    file. A ``RetryLaterError``, or any other failure, clears the session and propagates.
    """
    sessions = state.get(SessionState)
    settings = sessions.settings
    stored = replace(record, scope=settings.scope, expires_in=settings.expires_in)
    if stored.access_token is None:
        state.remove_header(AUTHORIZATION)
    else:
        state.set_header(AUTHORIZATION, f"{stored.token_type} {stored.access_token}")
    sessions.set_current(Session(stored, LoginKind.STORED_SESSION, settings.session_file))
    renewable = True
    try:
        yield from renew(state, stored, "login")
    except FullLoginRequiredError:
        renewable = False
    except BaseException:
        state.remove_header(AUTHORIZATION)
        sessions.set_current(None)
        raise
    if renewable:
        set_logged_in(state, True)
        install_session_hook(state, SessionHookImpl())
        return
    state.remove_header(AUTHORIZATION)
    sessions.set_current(None)
    yield from full_login(state, options, device_token=record.device_token or new_device_token())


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
        raise TypeError(f"token_type must be a str, not {type(token_type).__name__}")
    if not token_type:
        raise ValueError("token_type must not be empty")
    if access is None and refresh is None:
        raise ValueError(
            "login_with_tokens needs an access_token or a refresh_token; neither given"
        )
    end_login(state)
    record = SessionRecord(
        token_type=token_type,
        access_token=access,
        refresh_token=refresh,
        device_token=device,
        # The caller's tokens were issued at a time the library doesn't know.
        issued_at=None,
        expires_in=None,
        scope=None,
    )
    yield from commit(state, record, LoginKind.TOKEN, save_record=True)


def _caller_token(name: str, value: object) -> str | None:
    """Return a token argument as given, ``None`` for ``None`` or ``""``; other types raise."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str or None, not {type(value).__name__}")
    return value or None


def full_login(state: ClientState, options: LoginOptions, *, device_token: str) -> Routine[None]:
    """Log in with the username and password, through the verification Robinhood asks for.

    Args:
        state: The client's state.
        options: The ``login`` call's arguments.
        device_token: The device token the tokens are issued to.
    """
    login_request = yield from _login_request(state, options, device_token)
    first = yield from send_login(state, login_request.body())
    if isinstance(first, Refusal):
        if first.workflow_id is None:
            raise first.error
        yield from run_verification(state, device_token=device_token, workflow_id=first.workflow_id)
        answer = yield from relogin(state, login_request.body())
    else:
        answer = first
    record = token_record(answer, device_token=device_token, issued_at=state.clock.now())
    yield from commit(state, record, LoginKind.FULL, save_record=True)


def _login_request(
    state: ClientState, options: LoginOptions, device_token: str
) -> Routine[wire.LoginRequest]:
    # ``input`` and ``getpass.getpass`` are looked up when called, so a test's stand-ins answer.
    username = options.username or (yield from blocking(lambda: input("Robinhood username: ")))
    password = options.password or (
        yield from blocking(lambda: getpass.getpass("Robinhood password: "))
    )
    if not options.gr_token:
        logger.warning(NO_CAPTCHA)
    settings = state.get(SessionState).settings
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


def send_login(state: ClientState, body: JSONValue) -> Routine[Answer | Refusal]:
    """Post the login; return its answer, or its 403 with the workflow that names.

    Raises:
        RequestFailedError: Any failure but a 403, as the request path raised it.
    """
    refusal: Refusal | None = None
    try:
        return (
            yield from exchange(
                state, "POST", wire.TOKEN_URL, params=None, json=body, data=None, hooked=False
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
        _text(error.body, "verification_workflow", "id"),
        _text(error.body, "verification_workflow", "workflow_status"),
    )


def relogin(state: ClientState, body: JSONValue) -> Routine[Answer]:
    """Post the login again after a completed verification, under the re-login waits.

    Raises:
        VerificationTimeoutError: The third re-login was still processing.
        RequestFailedError: Another refusal or failure, as the request path raised it.
    """
    for seconds in RELOGIN_WAITS:
        yield from wait(seconds)
        answer = yield from send_login(state, body)
        if not isinstance(answer, Refusal):
            return answer
        if answer.workflow_status != STILL_PROCESSING:
            raise answer.error
    raise VerificationTimeoutError(RELOGIN_STEP)


def token_record(answer: Answer, *, device_token: str, issued_at: float) -> SessionRecord:
    """Build the session record from Robinhood's token answer.

    ``expires_in`` and ``scope`` are taken when the answer holds them well typed, else absent.

    Raises:
        UnexpectedResponseError: The answer has no access token or token type; it names which.
    """
    value = answer.value if isinstance(answer.value, dict) else {}
    access_token = _text(value.get("access_token"))
    token_type = _text(value.get("token_type"))
    if access_token is None or token_type is None:
        field = "access_token" if access_token is None else "token_type"
        raise UnexpectedResponseError(
            method="POST", url=wire.TOKEN_URL, status=answer.status, detail=f"no {field}"
        )
    expires_in = value.get("expires_in")
    return SessionRecord(
        token_type=token_type,
        access_token=access_token,
        refresh_token=_text(value.get("refresh_token")),
        device_token=device_token,
        issued_at=issued_at,
        expires_in=expires_in
        if isinstance(expires_in, int) and not isinstance(expires_in, bool) and expires_in >= 1
        else None,
        scope=_text(value.get("scope")),
    )


def commit(
    state: ClientState, record: SessionRecord, kind: LoginKind, *, save_record: bool
) -> Routine[None]:
    """End a login that succeeded: save, authorize, set the session and the flag, install the hook.

    A save that fails with ``OSError`` logs one WARNING naming the file; the commit goes on.

    Args:
        state: The client's state.
        record: The session its login built, committed unchanged.
        kind: How the client logged in.
        save_record: Whether to save the record when storing is on.
    """
    settings = state.get(SessionState).settings
    session_file = settings.session_file if settings.store_session else None
    if save_record and session_file is not None:
        saved = yield from _save(session_file, record)
        if not saved:
            logger.warning(SAVE_FAILED, session_file)
    if record.access_token is not None:
        state.set_header(AUTHORIZATION, f"{record.token_type} {record.access_token}")
    state.get(SessionState).set_current(Session(record, kind, session_file))
    set_logged_in(state, True)
    install_session_hook(state, SessionHookImpl())


def _save(path: Path, record: SessionRecord) -> Routine[bool]:
    try:
        handle = yield from locked(path)
        try:
            yield from save(path, record)
        finally:
            handle.release()
    except OSError:
        return False
    return True


def _text(value: object, *path: str) -> str | None:
    """Return the non-empty ``str`` at ``path`` through nested JSON objects, or None."""
    for key in path:
        if not isinstance(value, dict):
            return None
        value = cast("dict[str, object]", value).get(key)
    return value if isinstance(value, str) and value else None
