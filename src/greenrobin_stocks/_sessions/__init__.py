"""The sessions package: login, logout and session renewal.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It fills
the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and ``CLIENT_DOC``
by the contract ``greenrobin_stocks._core.seam`` states. Its ``construct`` also takes the
client's session settings, each by keyword.
"""

import os
from typing import TypedDict, Unpack

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore, requires_login
from greenrobin_stocks._sessions.errors import (
    FullLoginRequiredError,
    SessionUsernameMismatchError,
    VerificationTimeoutError,
)
from greenrobin_stocks._sessions.login import (
    BEARER,
    LoginOptions,
    end_login,
    login_state,
    run_login,
    token_login,
)
from greenrobin_stocks._sessions.refresh import refresh_session
from greenrobin_stocks._sessions.settings import resolve_settings
from greenrobin_stocks._sessions.state import LoginKind, LoginState, SessionState

__all__ = [
    "FullLoginRequiredError",
    "LoginKind",
    "LoginState",
    "SessionUsernameMismatchError",
    "VerificationTimeoutError",
]

CLIENT_DOC = """\
The session file is ``<session_dir>/robinhood<session_name>.session.json``. Its settings are
checked when the client is built: a setting of the wrong type raises ``TypeError``, and an
``expires_in`` below 1 raises ``ValueError``, each naming the setting.

``session_dir`` is a ``str`` or an ``os.PathLike`` giving a ``str``. ``None`` or ``""``, the
default, means ``~/.tokens``, read from the home directory when the client is built; where there
is no home directory, building the client raises ``RuntimeError``, so pass ``session_dir``, even
with ``store_session=False``. A relative ``session_dir`` is resolved against the working
directory once, when the client is built, so a later change of directory moves nothing. A
leading ``~`` or ``~user`` names that home directory, expanded when the client is built; one
that can't be expanded raises ``RuntimeError``: no home directory, or on POSIX an unknown user.
Keep the directory writable by you only: a session file found there that another user owns is used,
with only a WARNING, so another user who can write there could plant one holding their own tokens.
``session_name``, a ``str``, is added to the file's name to keep several sessions apart, such as
one for each account; ``""`` by default. One holding ``/``, ``..`` or the system's path separator
(``\\`` on Windows) raises ``ValueError``, since it would name a file elsewhere.

``store_session``, a ``bool``, says whether a login stores its session: with ``True``, the
default, a login uses and writes the session file; with ``False``, the client keeps its
session in memory and leaves any session file as it is, so every ``login`` is a full login.
Clients of one account may share one session file. A client logged in with a username takes
from it only a pair another sharer saved for that username: any other pair makes the call
that renews the session raise ``SessionUsernameMismatchError``, sending nothing.

``expires_in``, an ``int`` of at least 1 second, and ``scope``, a ``str``, are sent with the
login as the token lifetime and scope asked for; they default to ``86400`` and
``"internal"``. A session is renewed once its token is within 60 seconds of the end of its
lifetime, so a session whose lifetime is 60 seconds or less renews before every request.

``keep_alive_age``, in seconds, a positive finite number or ``None``, is the keep-alive: a
session older than it whose issue time is known is renewed before the client's next call. Its
default, ``86400`` (24 hours), is the token lifetime a login asks for by default; Robinhood
doesn't say how long a session lasts. ``None`` turns the keep-alive off. Zero, a negative number,
NaN, infinity or an ``int`` too large for a ``float`` raise ``ValueError``, and another type
``TypeError``, each naming the setting. A session of unknown age, such as one from a token login,
gets no keep-alive until its first renewal."""


class SessionConstructArgs(TypedDict):
    """The constructors' session settings, which both pass to ``construct`` on every client.

    Each key is the constructor parameter of the same name, passed as the caller gave it or
    as its default. The hook's body reads them as ``settings[...]``.
    """

    session_dir: str | os.PathLike[str] | None
    session_name: str
    store_session: bool
    expires_in: int
    scope: str
    keep_alive_age: float | None


class SyncMethods(SyncCore):
    """The session methods on ``Client``."""

    def login(
        self,
        username: str | None = None,
        password: str | None = None,
        *,
        gr_token: str | None = None,
        force_sms: bool = False,
    ) -> None:
        """Log in with a username and password, verified by app approval or by SMS.

        The arguments' types are checked first; then the client ends its current login. With
        ``store_session`` on, a stored session in the session file is tried first, with no
        approval and no prompt; a full login, which posts the credentials, follows only when that
        session can't be used or refreshed. When Robinhood asks to verify a full login, approve it
        in the Robinhood app; when no approval comes within 120 seconds, or with ``force_sms``,
        the login asks on the terminal for the code Robinhood sends by SMS or email. With
        ``store_session`` on, the session is then written to the session file, readable by its
        owner only; each account needs its own session file. If that write fails, a WARNING
        names the file, and the client stays logged in with nothing stored. When the login raises
        after its type checks, the client stays logged out and no session file is written. The
        authentication guide describes the stored session and the session file.

        Args:
            username: The Robinhood username; asked for on the terminal when not given.
            password: The Robinhood password; asked for without echo when not given.
            gr_token: A CAPTCHA token. Without one a warning is logged, and Robinhood may
                refuse the login.
            force_sms: Whether to ask for the verification by SMS instead of app approval.

        Raises:
            TypeError: ``username``, ``password`` or ``gr_token`` is not a ``str`` or ``None``,
                or ``force_sms`` is not a ``bool``; the message names it. Nothing is sent, and
                the client's login and the session file are as they were.
            SessionUsernameMismatchError: With ``store_session`` on, the session file records
                another username than the one given, or none, such as one ``login_with_tokens``
                wrote, or another than the one typed at the prompt; the file is left as it is.
                A full login's save checks the file again, since the login may have waited
                minutes for its approval: when another username's session was saved there
                meanwhile, the new session is dropped and the client stays logged out.
            RequestRefusedError: Robinhood refused the login, such as for wrong credentials.
            VerificationTimeoutError: The verification was not completed in time.
            UnexpectedResponseError: Robinhood's answer is one the login can't use, such as a
                token answer with no access token or token type, a verification that names no
                machine id, or a challenge the login can't answer.
            RetryLaterError: Robinhood answered a request of the login 429 or 503, the
                credentials' post and the verification's requests included. When it answered
                the stored session's refresh so, no full login follows, and the session file is
                kept.
            RequestFailedError: Another request of the login failed, the stored session's
                check included, or the stored session's refresh failed before its connection
                was made, which goes on to no full login; the session file is then kept.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked; raised before Robinhood issues or
                rotates any token.
            EOFError: Standard input ended while a prompt waited, as it does at once in a job
                with nothing on standard input.
        """
        self._run(
            run_login(
                self._state,
                LoginOptions(
                    username=username, password=password, gr_token=gr_token, force_sms=force_sms
                ),
            )
        )

    def login_with_tokens(
        self,
        *,
        access_token: str | None = None,
        refresh_token: str | None = None,
        device_token: str | None = None,
        token_type: str = BEARER,
    ) -> None:
        """Log in from an access token, a refresh token or both that you already hold.

        The login sends nothing: Robinhood first sees the tokens on the client's next request.
        The client first ends its current login. With ``store_session`` on, the tokens are
        written to the session file, readable by its owner only, so a later ``login`` given no
        username can reuse them; if the session file or its lock file can't be read, written or
        locked, a WARNING names the file and the client stays logged in. When the file it
        replaces records a username, a WARNING names the file: the clients logged in with that
        username and sharing the file raise ``SessionUsernameMismatchError`` at their next
        renewal. ``None`` and ``""`` count as a token not given.

        Args:
            access_token: The access token.
            refresh_token: The refresh token.
            device_token: The device token the tokens were issued with. Without it the
                session can't be renewed: the first call that needs a renewal raises
                ``FullLoginRequiredError``, which a login given only a refresh token
                needs at once.
            token_type: The tokens' type, sent before the access token in
                ``Authorization``.

        Raises:
            TypeError: An argument is not a ``str`` (or ``None`` for a token); the message
                names it.
            ValueError: Neither ``access_token`` nor ``refresh_token`` is given, or
                ``token_type`` is empty; the message names what is missing.
        """
        self._run(
            token_login(
                self._state,
                access_token=access_token,
                refresh_token=refresh_token,
                device_token=device_token,
                token_type=token_type,
            )
        )

    @requires_login
    def logout(self) -> None:
        """End the client's login; it sends nothing and leaves the session file in place.

        Delete the session file to end the stored session too.

        Raises:
            LoginRequiredError: The client is not logged in.
        """
        end_login(self._state)

    def get_login_state(self) -> LoginState:
        """Return the client's login state: whether it is logged in, how, and its session file.

        Returns:
            The login state; this never raises.
        """
        return login_state(self._state)

    @requires_login
    def refresh_token(self) -> None:
        """Renew the session once, and save the new pair for every sharer of the session file.

        A scheduled job calls this to keep a stored session alive; the authentication guide
        shows how. The refresh rotates the pair, so every other copy of the old tokens stops
        working: the refresh token at once, the access token within minutes. When another
        sharer of the session file received a new pair from Robinhood after the call started,
        the call takes that pair instead and sends nothing. The new pair is not handed back.
        With ``store_session`` off, the new pair stays in memory. A new pair that can't be saved
        doesn't raise: a WARNING names the file, and the client goes on with the pair.

        Raises:
            LoginRequiredError: The client is not logged in, or a logout ended its login during
                the call.
            FullLoginRequiredError: The session can't be renewed, for a reason that exception
                lists.
            SessionUsernameMismatchError: With ``store_session`` on, the client logged in with
                a username, and the session file holds a pair another sharer saved for another
                username or for none; nothing is sent.
            RetryLaterError: Robinhood answered the refresh 429 or 503; the session is
                unchanged.
            ConnectionFailedError: The refresh's connection was never made, so nothing was
                sent; the session is unchanged.
            RequestTimeoutError: The refresh timed out before its connection was made, so
                nothing was sent; the session is unchanged. A timeout after the refresh was
                sent raises ``FullLoginRequiredError``.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked; raised before the refresh is sent.
        """
        self._run(refresh_session(self._state))


class AsyncMethods(AsyncCore):
    """The session methods on ``AsyncClient``, as coroutines."""

    async def login(
        self,
        username: str | None = None,
        password: str | None = None,
        *,
        gr_token: str | None = None,
        force_sms: bool = False,
    ) -> None:
        """Log in with a username and password, verified by app approval or by SMS.

        The arguments' types are checked first; then the client ends its current login. With
        ``store_session`` on, a stored session in the session file is tried first, with no
        approval and no prompt; a full login, which posts the credentials, follows only when that
        session can't be used or refreshed. When Robinhood asks to verify a full login, approve it
        in the Robinhood app; when no approval comes within 120 seconds, or with ``force_sms``,
        the login asks on the terminal for the code Robinhood sends by SMS or email. With
        ``store_session`` on, the session is then written to the session file, readable by its
        owner only; each account needs its own session file. If that write fails, a WARNING
        names the file, and the client stays logged in with nothing stored. When the login raises
        after its type checks, the client stays logged out and no session file is written. The
        authentication guide describes the stored session and the session file.

        A terminal prompt (the username, the password or the code) waits in a worker
        thread, which can't be interrupted: cancelling the login while a prompt waits,
        ``asyncio.timeout`` included, takes effect only once the prompt is answered.

        Args:
            username: The Robinhood username; asked for on the terminal when not given.
            password: The Robinhood password; asked for without echo when not given.
            gr_token: A CAPTCHA token. Without one a warning is logged, and Robinhood may
                refuse the login.
            force_sms: Whether to ask for the verification by SMS instead of app approval.

        Raises:
            TypeError: ``username``, ``password`` or ``gr_token`` is not a ``str`` or ``None``,
                or ``force_sms`` is not a ``bool``; the message names it. Nothing is sent, and
                the client's login and the session file are as they were.
            SessionUsernameMismatchError: With ``store_session`` on, the session file records
                another username than the one given, or none, such as one ``login_with_tokens``
                wrote, or another than the one typed at the prompt; the file is left as it is.
                A full login's save checks the file again, since the login may have waited
                minutes for its approval: when another username's session was saved there
                meanwhile, the new session is dropped and the client stays logged out.
            RequestRefusedError: Robinhood refused the login, such as for wrong credentials.
            VerificationTimeoutError: The verification was not completed in time.
            UnexpectedResponseError: Robinhood's answer is one the login can't use, such as a
                token answer with no access token or token type, a verification that names no
                machine id, or a challenge the login can't answer.
            RetryLaterError: Robinhood answered a request of the login 429 or 503, the
                credentials' post and the verification's requests included. When it answered
                the stored session's refresh so, no full login follows, and the session file is
                kept.
            RequestFailedError: Another request of the login failed, the stored session's
                check included, or the stored session's refresh failed before its connection
                was made, which goes on to no full login; the session file is then kept.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked; raised before Robinhood issues or
                rotates any token.
            EOFError: Standard input ended while a prompt waited, as it does at once in a job
                with nothing on standard input.
        """
        await self._run(
            run_login(
                self._state,
                LoginOptions(
                    username=username, password=password, gr_token=gr_token, force_sms=force_sms
                ),
            )
        )

    async def login_with_tokens(
        self,
        *,
        access_token: str | None = None,
        refresh_token: str | None = None,
        device_token: str | None = None,
        token_type: str = BEARER,
    ) -> None:
        """Log in from an access token, a refresh token or both that you already hold.

        The login sends nothing: Robinhood first sees the tokens on the client's next request.
        The client first ends its current login. With ``store_session`` on, the tokens are
        written to the session file, readable by its owner only, so a later ``login`` given no
        username can reuse them; if the session file or its lock file can't be read, written or
        locked, a WARNING names the file and the client stays logged in. When the file it
        replaces records a username, a WARNING names the file: the clients logged in with that
        username and sharing the file raise ``SessionUsernameMismatchError`` at their next
        renewal. ``None`` and ``""`` count as a token not given.

        Args:
            access_token: The access token.
            refresh_token: The refresh token.
            device_token: The device token the tokens were issued with. Without it the
                session can't be renewed: the first call that needs a renewal raises
                ``FullLoginRequiredError``, which a login given only a refresh token
                needs at once.
            token_type: The tokens' type, sent before the access token in
                ``Authorization``.

        Raises:
            TypeError: An argument is not a ``str`` (or ``None`` for a token); the message
                names it.
            ValueError: Neither ``access_token`` nor ``refresh_token`` is given, or
                ``token_type`` is empty; the message names what is missing.
        """
        await self._run(
            token_login(
                self._state,
                access_token=access_token,
                refresh_token=refresh_token,
                device_token=device_token,
                token_type=token_type,
            )
        )

    @requires_login
    async def logout(self) -> None:
        """End the client's login; it sends nothing and leaves the session file in place.

        Delete the session file to end the stored session too.

        Raises:
            LoginRequiredError: The client is not logged in.
        """
        end_login(self._state)

    async def get_login_state(self) -> LoginState:
        """Return the client's login state: whether it is logged in, how, and its session file.

        Returns:
            The login state; this never raises.
        """
        return login_state(self._state)

    @requires_login
    async def refresh_token(self) -> None:
        """Renew the session once, and save the new pair for every sharer of the session file.

        A scheduled job calls this to keep a stored session alive; the authentication guide
        shows how. The refresh rotates the pair, so every other copy of the old tokens stops
        working: the refresh token at once, the access token within minutes. When another
        sharer of the session file received a new pair from Robinhood after the call started,
        the call takes that pair instead and sends nothing. The new pair is not handed back.
        With ``store_session`` off, the new pair stays in memory. A new pair that can't be saved
        doesn't raise: a WARNING names the file, and the client goes on with the pair.

        Raises:
            LoginRequiredError: The client is not logged in, or a logout ended its login during
                the call.
            FullLoginRequiredError: The session can't be renewed, for a reason that exception
                lists.
            SessionUsernameMismatchError: With ``store_session`` on, the client logged in with
                a username, and the session file holds a pair another sharer saved for another
                username or for none; nothing is sent.
            RetryLaterError: Robinhood answered the refresh 429 or 503; the session is
                unchanged.
            ConnectionFailedError: The refresh's connection was never made, so nothing was
                sent; the session is unchanged.
            RequestTimeoutError: The refresh timed out before its connection was made, so
                nothing was sent; the session is unchanged. A timeout after the refresh was
                sent raises ``FullLoginRequiredError``.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked; raised before the refresh is sent.
        """
        await self._run(refresh_session(self._state))


def construct(state: ClientState, **settings: Unpack[SessionConstructArgs]) -> None:
    r"""Set up this slot's part of a new client; its constructor calls this once.

    ``CLIENT_DOC`` states the settings: each one's type, default and the values it refuses.

    Args:
        state: The new client's state.
        **settings: The constructor's session settings, as ``SessionConstructArgs`` lists
            them.

    Raises:
        TypeError: A setting has a type it doesn't accept; the message names it.
        ValueError: A setting is outside the range ``CLIENT_DOC`` states, or ``session_name``
            holds ``/``, ``..`` or the system's path separator (``\`` on Windows); the
            message names it.
        RuntimeError: ``session_dir`` names no directory and there is no home directory,
            or starts with a ``~`` or ``~user`` that can't be expanded.
    """
    state.register(SessionState(settings=resolve_settings(settings)))
