"""The exceptions a login and a renewal raise on their own, beside the request path's."""

from pathlib import Path
from typing import Final

from greenrobin_stocks._core import GreenrobinStocksError, LoginRequiredError

_FULL_LOGIN_MESSAGE: Final[str] = (
    "the session can't be renewed, so a full login is needed: call login(), which may need "
    "approval in the Robinhood app"
)

# The step each VerificationTimeoutError names; verification.py and login.py raise with them.
CHALLENGE_STEP: Final = "challenge read"
APPROVAL_STEP: Final = "app approval"
CODE_STEP: Final = "verification code"
COMPLETION_STEP: Final = "workflow completion"
RELOGIN_STEP: Final = "re-login"

# What ran out at each step, in the user's terms.
_STEP_WORDS: Final[dict[str, str]] = {
    CHALLENGE_STEP: "no verification challenge came to answer",
    APPROVAL_STEP: (
        "the login wasn't approved in the Robinhood app in time, and no SMS code was offered "
        "in its place"
    ),
    CODE_STEP: "no verification code was accepted in time",
    COMPLETION_STEP: "Robinhood didn't mark the verification approved in time",
    RELOGIN_STEP: "Robinhood was still processing the verification at the last login try",
}


class VerificationTimeoutError(GreenrobinStocksError):
    """A login's verification was not completed in time.

    Robinhood asked to verify the login (approve it in the app, or enter a code sent by SMS
    or email), and one step of that verification ran out of time. The client stays logged
    out.

    Attributes:
        step: The step that ran out, one of ``"challenge read"`` (no challenge came to
            answer), ``"app approval"``, ``"verification code"``, ``"workflow completion"``
            (Robinhood didn't mark the workflow approved) and ``"re-login"`` (the login posted
            again after the verification was still processing at its last try); the message
            says what ran out, in words, and to log in again.
    """

    def __init__(self, step: str) -> None:
        """Build the exception and its message, saying what ran out at ``step``.

        Args:
            step: The verification step that ran out of time.
        """
        self.step = step
        words = _STEP_WORDS.get(step, f"the {step} step ran out of time")
        super().__init__(
            f"the login's verification timed out: {words}; log in again to start a new one"
        )


class FullLoginRequiredError(LoginRequiredError):
    """The session can't be renewed: only a full login will do.

    It derives from ``LoginRequiredError``: both mean "call ``login()``", so
    ``except LoginRequiredError`` catches this too.

    Raised by a call that needed to renew the session when Robinhood refused the refresh, its
    answer was lost once sent (a timeout or a broken connection, after which the refresh is
    never sent again, since Robinhood may already have rotated the pair) or held no new pair,
    when the session has no refresh token or no device token to refresh with, or when its
    pair was already marked dead by an earlier failure.

    Until the client logs in again, or until another sharer of the session file saves a new
    pair there, each later call that needs the session raises this again without sending
    anything. A refresh Robinhood answers 429 or 503 raises ``RetryLaterError`` instead, and
    one whose connection was never made raises ``ConnectionFailedError``, or
    ``RequestTimeoutError`` when it timed out before its connection was made; each leaves the
    session usable.

    The message is fixed text and holds no token. When Robinhood's answer or the lack of one
    is the reason, the request path's exception is the ``__cause__``.
    """

    def __init__(self) -> None:
        """Build the exception with its fixed message."""
        super().__init__(_FULL_LOGIN_MESSAGE)


class SessionUsernameMismatchError(GreenrobinStocksError):
    """The session file holds a session that isn't the client's username's.

    A full login records its username in the session file it writes. ``login()`` raises this
    when the file records another username, or, given a username, records none, such as a
    token login's file; ``login()`` and ``refresh_token()`` each say when. A client logged in
    with a username raises it too when a renewal finds in the file a pair another sharer
    saved for another username or for none. Either way the file is left as it is.

    The message names the file and the remedy, and no username.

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
            f"the session file {session_file} holds a session that isn't this username's: give "
            "each account its own session file, with a different session_name or session_dir"
        )
