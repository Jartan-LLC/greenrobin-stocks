"""The sessions package: login, logout and session renewal.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only, through
the names every slot has, which the composition (``_clients.py``) and the package root read
the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state and its session settings by
  keyword (``construct(state, **settings)``), to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

Other slots that keep a private file of their own write it with ``write_private``, importable
from here, so every such file follows one rule: ``0600`` after every write, a directory the
library creates ``0700``, an existing directory's mode kept.
"""

import os
from typing import TypedDict, Unpack

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore, requires_login
from greenrobin_stocks._sessions.errors import (
    FullLoginRequiredError,
    SessionUsernameMismatchError,
    VerificationTimeoutError,
)
from greenrobin_stocks._sessions.keepalive import check_keep_alive_age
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
from greenrobin_stocks._sessions.store import write_private as write_private

__all__ = [
    "FullLoginRequiredError",
    "LoginKind",
    "LoginState",
    "SessionUsernameMismatchError",
    "VerificationTimeoutError",
]

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = """\
The session file is ``<session_path>/robinhood<session_name>.session.json``. Its settings are
checked when the client is built: a setting of the wrong type raises ``TypeError``, and an
``expires_in`` below 1 raises ``ValueError``, each naming the setting.

``session_path`` is a ``str`` or an ``os.PathLike`` giving a ``str``. ``None`` or ``""``, the
default, means ``~/.tokens``, read from the home directory when the client is built; where
there is no home directory, pass ``session_path``, even with ``store_session=False``. A
relative ``session_path`` is resolved against the working directory once, when the client is
built, so a later change of directory moves nothing; ``~`` is not expanded. ``session_name``,
a ``str``, is added to the file's name, ``""`` by default.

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
default, ``86400`` (24 hours), is unproven: Robinhood doesn't state a session's lifetime, and
the authentication guide gives the grounds for it. ``None`` turns the keep-alive off. Zero, a
negative number, NaN or infinity raise ``ValueError``, and another type ``TypeError``, each
naming the setting. A session of unknown age, such as one from a token login, gets no
keep-alive until its first renewal."""


class SessionConstructArgs(TypedDict):
    """The constructors' session settings, which both pass to ``construct`` on every client.

    Each key is the constructor parameter of the same name, passed as the caller gave it or
    as its default. The hook's body reads them as ``settings[...]``.
    """

    session_path: str | os.PathLike[str] | None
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

        The client first ends its current login. With ``store_session`` on, the session file
        records the username of the full login that wrote it. Given a ``username``, the login
        raises before anything is sent when the file records another username, or none, such as
        one ``login_with_tokens`` wrote: each account needs its own session file. Given no
        ``username``, it uses any session file, but a username then typed at the prompt, asked
        for only on the way to a full login, raises before that login is posted when the file
        records another username. A session file holding an access token is checked with one
        request: when Robinhood accepts the token, the client is logged in from the stored
        session, with no approval and no prompt. When it answers 401, or the file holds no
        access token, the stored session is refreshed first, and a full login with the file's
        device token follows only when the stored session can't be refreshed. A full login posts
        the credentials. When Robinhood asks to verify the login, approve it in the Robinhood
        app; when no approval comes within 120 seconds, or with ``force_sms``, the login asks on
        the terminal for the code Robinhood sends by SMS or email. Once the login succeeds, the
        client is logged in, and with ``store_session`` on its session is written to the session
        file, readable by its owner only. When the login raises, the client stays logged out and
        no session file is written. With ``store_session`` off, any session file is left as it
        is.

        Args:
            username: The Robinhood username; asked for on the terminal when not given.
            password: The Robinhood password; asked for without echo when not given.
            gr_token: A CAPTCHA token. Without one a warning is logged, and Robinhood may
                refuse the login.
            force_sms: Whether to ask for the verification by SMS instead of app approval.

        Raises:
            SessionUsernameMismatchError: With ``store_session`` on, ``username`` is given
                and the session file records another username, compared ignoring case and
                leading or trailing spaces, or none, and nothing is sent; or a username typed
                at the prompt differs from the one the file records, and no login is posted;
                or the file records another username when the full login comes to save, saved
                by another account's login since this one read it, and the new session is
                dropped. The file is left as it is; use a different ``session_name`` or
                ``session_path`` for this account.
            RequestRefusedError: Robinhood refused the login, such as for wrong
                credentials; ``status`` and ``body`` hold its answer.
            VerificationTimeoutError: The verification was not completed in time; its
                ``step`` names the step that ran out.
            RetryLaterError: Robinhood answered the stored session's refresh 429 or 503,
                or such an answer to an earlier refresh of the same pair still holds it off
                and the refresh wasn't sent; no full login follows, and the session file is
                kept.
            RequestFailedError: Another request of the login failed, the stored session's
                check included, or the stored session's refresh failed before its connection
                was made, which goes on to no full login; the session file is then kept.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked. It is raised before Robinhood
                issues or rotates any token, so the session file is as it was.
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

        The login sends nothing and asks for nothing: Robinhood first sees the tokens on the
        client's next request. Given only a refresh token, the client is logged in with no
        access token. The client first ends its current login, once the arguments are checked;
        with ``store_session`` on, the tokens are written to the session file, readable by its
        owner only, so a later ``login`` given no username, on any client, can reuse them; with
        it off, any session file is left as it is. A session file or lock file that can't be
        read, written or locked doesn't raise: a WARNING names the file, and the client stays
        logged in. When the session file it replaces records a username, a WARNING names the
        file: the clients logged in with that username and sharing the file raise
        ``SessionUsernameMismatchError`` at their next renewal. ``None`` and ``""`` count as a
        token not given.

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

        A scheduled job calls this to keep a stored session alive. The call sends one
        refresh, which rotates the pair: every other copy of the old tokens stops working.
        When another sharer of the session file saved a new pair after the call started, the
        call takes that pair instead and sends nothing. The new pair is not handed back.
        With ``store_session`` off, the new pair stays in memory and any session file is
        left as it is.

        Raises:
            LoginRequiredError: The client is not logged in.
            FullLoginRequiredError: The session can't be renewed: Robinhood refused the
                refresh, its answer was lost once sent or held no new pair, the session has
                no refresh or device token, or its pair was already marked dead. Call
                ``login()``.
            SessionUsernameMismatchError: With ``store_session`` on, the client logged in
                with a username, and the session file holds a pair another sharer saved for
                another username or for none. Nothing is sent and the session is unchanged;
                give each account its own session file.
            RetryLaterError: Robinhood answered the refresh 429 or 503, or such an answer
                to an earlier refresh still holds the pair off and nothing was sent; the
                session is unchanged, so call again once ``retry_after`` seconds have passed.
            ConnectionFailedError: The refresh's connection was never made (refused, or a
                host name that doesn't resolve), so nothing was sent; the session is
                unchanged, so call again later.
            RequestTimeoutError: The refresh timed out before its connection was made, so
                nothing was sent; the session is unchanged, so call again later. A timeout
                after the refresh was sent raises ``FullLoginRequiredError``.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked. It is raised before the refresh
                is sent, so the session is unchanged. A new pair that can't be saved doesn't
                raise: a WARNING names the file, and the client goes on with the pair.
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

        The client first ends its current login. With ``store_session`` on, the session file
        records the username of the full login that wrote it. Given a ``username``, the login
        raises before anything is sent when the file records another username, or none, such as
        one ``login_with_tokens`` wrote: each account needs its own session file. Given no
        ``username``, it uses any session file, but a username then typed at the prompt, asked
        for only on the way to a full login, raises before that login is posted when the file
        records another username. A session file holding an access token is checked with one
        request: when Robinhood accepts the token, the client is logged in from the stored
        session, with no approval and no prompt. When it answers 401, or the file holds no
        access token, the stored session is refreshed first, and a full login with the file's
        device token follows only when the stored session can't be refreshed. A full login posts
        the credentials. When Robinhood asks to verify the login, approve it in the Robinhood
        app; when no approval comes within 120 seconds, or with ``force_sms``, the login asks on
        the terminal for the code Robinhood sends by SMS or email. Once the login succeeds, the
        client is logged in, and with ``store_session`` on its session is written to the session
        file, readable by its owner only. When the login raises, the client stays logged out and
        no session file is written. With ``store_session`` off, any session file is left as it
        is.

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
            SessionUsernameMismatchError: With ``store_session`` on, ``username`` is given
                and the session file records another username, compared ignoring case and
                leading or trailing spaces, or none, and nothing is sent; or a username typed
                at the prompt differs from the one the file records, and no login is posted;
                or the file records another username when the full login comes to save, saved
                by another account's login since this one read it, and the new session is
                dropped. The file is left as it is; use a different ``session_name`` or
                ``session_path`` for this account.
            RequestRefusedError: Robinhood refused the login, such as for wrong
                credentials; ``status`` and ``body`` hold its answer.
            VerificationTimeoutError: The verification was not completed in time; its
                ``step`` names the step that ran out.
            RetryLaterError: Robinhood answered the stored session's refresh 429 or 503,
                or such an answer to an earlier refresh of the same pair still holds it off
                and the refresh wasn't sent; no full login follows, and the session file is
                kept.
            RequestFailedError: Another request of the login failed, the stored session's
                check included, or the stored session's refresh failed before its connection
                was made, which goes on to no full login; the session file is then kept.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked. It is raised before Robinhood
                issues or rotates any token, so the session file is as it was.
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

        The login sends nothing and asks for nothing: Robinhood first sees the tokens on the
        client's next request. Given only a refresh token, the client is logged in with no
        access token. The client first ends its current login, once the arguments are checked;
        with ``store_session`` on, the tokens are written to the session file, readable by its
        owner only, so a later ``login`` given no username, on any client, can reuse them; with
        it off, any session file is left as it is. A session file or lock file that can't be
        read, written or locked doesn't raise: a WARNING names the file, and the client stays
        logged in. When the session file it replaces records a username, a WARNING names the
        file: the clients logged in with that username and sharing the file raise
        ``SessionUsernameMismatchError`` at their next renewal. ``None`` and ``""`` count as a
        token not given.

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

        A scheduled job calls this to keep a stored session alive. The call sends one
        refresh, which rotates the pair: every other copy of the old tokens stops working.
        When another sharer of the session file saved a new pair after the call started, the
        call takes that pair instead and sends nothing. The new pair is not handed back.
        With ``store_session`` off, the new pair stays in memory and any session file is
        left as it is.

        Raises:
            LoginRequiredError: The client is not logged in.
            FullLoginRequiredError: The session can't be renewed: Robinhood refused the
                refresh, its answer was lost once sent or held no new pair, the session has
                no refresh or device token, or its pair was already marked dead. Call
                ``login()``.
            SessionUsernameMismatchError: With ``store_session`` on, the client logged in
                with a username, and the session file holds a pair another sharer saved for
                another username or for none. Nothing is sent and the session is unchanged;
                give each account its own session file.
            RetryLaterError: Robinhood answered the refresh 429 or 503, or such an answer
                to an earlier refresh still holds the pair off and nothing was sent; the
                session is unchanged, so call again once ``retry_after`` seconds have passed.
            ConnectionFailedError: The refresh's connection was never made (refused, or a
                host name that doesn't resolve), so nothing was sent; the session is
                unchanged, so call again later.
            RequestTimeoutError: The refresh timed out before its connection was made, so
                nothing was sent; the session is unchanged, so call again later. A timeout
                after the refresh was sent raises ``FullLoginRequiredError``.
            OSError: With ``store_session`` on, the session file, its lock file or their
                directory can't be read, created or locked. It is raised before the refresh
                is sent, so the session is unchanged. A new pair that can't be saved doesn't
                raise: a WARNING names the file, and the client goes on with the pair.
        """
        await self._run(refresh_session(self._state))


def construct(state: ClientState, **settings: Unpack[SessionConstructArgs]) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
        **settings: The constructor's session settings, as ``SessionConstructArgs`` lists
            them.

    Raises:
        TypeError: A setting has a type it doesn't accept, ``keep_alive_age`` included; the
            message names it.
        ValueError: ``expires_in`` is below 1, or ``keep_alive_age`` is zero, negative, NaN or
            infinite; the message names it.
        RuntimeError: ``session_path`` is unset and there is no home directory.
    """
    resolved = resolve_settings(settings)
    keep_alive_age = check_keep_alive_age(settings["keep_alive_age"])
    state.register(SessionState(settings=resolved, keep_alive_age=keep_alive_age))
