"""The exceptions a login and a renewal raise on their own, beside the request path's."""

from pathlib import Path
from typing import Final

from greenrobin_stocks._core import GreenrobinStocksError

# ``FullLoginRequiredError`` is raised with this message at each site rather than taking it
# as a default: the public API convention makes a parameter with a default keyword-only
# (A-2), which would break the positional ``FullLoginRequiredError(message)`` calls.
FULL_LOGIN_MESSAGE: Final[str] = (
    "The session can't be renewed, so a full login is needed: call login(), which may need "
    "approval in the Robinhood app."
)


class VerificationTimeoutError(GreenrobinStocksError):
    """A login's verification was not completed in time.

    Robinhood asked to verify the login (approve it in the app, or enter a code sent by SMS
    or email), and one step of that verification ran out of time. The client stays logged
    out; log in again to start a new verification.

    Attributes:
        step: The step that ran out, such as ``"app approval"`` or ``"verification code"``; the
            message names it too.
    """

    def __init__(self, step: str) -> None:
        """Build the exception and its message, naming the step that ran out.

        Args:
            step: The verification step that ran out of time.
        """
        self.step = step
        super().__init__(f"The login's verification was not completed in time: {step} step")


class FullLoginRequiredError(GreenrobinStocksError):
    """The session can't be renewed: only a full login will do.

    Raised by a call that needed to renew the session when Robinhood refused the refresh, its
    answer was lost once sent (a timeout or a broken connection, after which the refresh is
    never sent again, since Robinhood may already have rotated the pair) or held no new pair,
    when the session has no refresh token or no device token to refresh with, or when its
    pair was already marked dead by an earlier failure.

    Call ``login()`` to log in again; it may need approval in the Robinhood app. Until then,
    or until another sharer of the session file saves a new pair there, each later call
    that needs the session raises this again without sending anything. A refresh Robinhood
    answers 429 or 503 raises ``RetryLaterError`` instead, and one whose connection was never
    made (refused, or a host name that doesn't resolve) raises ``ConnectionFailedError``, or
    ``RequestTimeoutError`` when it timed out before its connection was made; each leaves the
    session usable.

    The message is fixed text and holds no token. When Robinhood's answer or the lack of one
    is the reason, the request path's exception is the ``__cause__``.
    """


class SessionUsernameMismatchError(GreenrobinStocksError):
    """The session file holds a session that isn't the client's username's.

    A full login records its username in the session file it writes. ``login()`` given a
    username raises this before it sends anything when the file records another username,
    ignoring case and leading or trailing spaces, or records none, such as one a token login
    wrote: the client stays logged out and the file is left as it is. ``login()`` given no
    username uses any session file, but raises this when the username typed at its prompt, on
    the way to a full login, differs from one the file records, before that login is posted.
    A full login whose file, by the time it saves, records another username, saved by another
    account's login meanwhile, raises it too: the file is left as it is, and the client stays
    logged out.

    A client whose session records a username raises it too when, renewing its session, it
    finds in the file a pair another sharer saved for another username or for none, such as
    a token login's: it sends nothing, and the file and the client's session are left as they
    are. A client logged in by token knows no username, and takes any sharer's pair.

    Each account needs its own session file, and so does a token login beside clients logged
    in with a username, so build the other client with a different ``session_name`` or
    ``session_path``. The message names the file and the remedy, and no username.

    Attributes:
        session_file: The session file.
    """

    def __init__(self, session_file: Path) -> None:
        """Build the exception and its message, naming the session file.

        Args:
            session_file: The session file whose recorded username differs, or is absent.
        """
        self.session_file = session_file
        super().__init__(
            f"The session file {session_file} holds a session that isn't this username's: give "
            "each account its own session file, with a different session_name or session_path"
        )
