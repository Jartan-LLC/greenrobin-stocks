"""The exceptions a login raises on its own, beside the request path's."""

from greenrobin_stocks._core import GreenrobinStocksError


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
