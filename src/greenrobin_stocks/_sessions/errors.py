"""The exceptions a login and a renewal raise on their own, beside the request path's."""

from typing import Final

from greenrobin_stocks._core import GreenrobinStocksError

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
        step: The step that ran out, such as ``"app approval"`` or ``"SMS code"``; the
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
    ``RequestTimeoutError`` when connecting timed out; each leaves the session usable.

    The message is fixed text and holds no token. When Robinhood's answer or the lack of one
    is the reason, the request path's exception is the ``__cause__``.
    """
