"""The exceptions a request to Robinhood raises when it fails."""

from typing import ClassVar

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._request.redaction import redact_url


class RequestFailedError(GreenrobinStocksError):
    """A request to Robinhood failed; catch it to handle every kind of request failure.

    Each failure raises one of its four kinds: ``RequestRefusedError``,
    ``UnexpectedResponseError``, ``RequestTimeoutError`` or ``ConnectionFailedError``. The
    message names the kind, the method, the redacted URL, the status when Robinhood
    answered, and a short reason. It never holds the response body, a header value or a
    query value, so it is safe to log; read the body from ``body``.

    Attributes:
        method: The request's method, upper-case, such as ``"GET"``.
        url: The URL the call requested, redacted: no query string, and every path
            segment holding a digit, such as an account number, shown as ``{id}``.
        status: The HTTP status Robinhood answered with, or ``None`` without an answer.
        body: The answer's body: the decoded JSON when it is JSON, else its text, ``""``
            when empty; ``None`` without an answer.
    """

    _phrase: ClassVar[str] = "Request failed"

    def __init__(
        self,
        *,
        method: str,
        url: str,
        status: int | None = None,
        body: object | None = None,
        detail: str | None = None,
    ) -> None:
        """Build the exception and its message, redacting ``url``.

        Args:
            method: The request's method, in any case.
            url: The URL the call requested, redacted here if it isn't already.
            status: The HTTP status of the answer, if there was one.
            body: The answer's body, if there was one.
            detail: A short fixed reason, added at the end of the message.
        """
        self.method = method.upper()
        self.url = redact_url(url)
        self.status = status
        self.body = body
        message = f"{self._phrase}: {self.method} {self.url}"
        if status is not None:
            message += f", status {status}"
        if detail is not None:
            message += f": {detail}"
        super().__init__(message)


class RequestRefusedError(RequestFailedError):
    """Robinhood answered with a status outside 200 to 299, such as a rejected order.

    ``status`` and ``body`` hold Robinhood's answer: for a rejection, its reason. A
    redirect left unfollowed, one without a ``Location``, raises it too.
    """

    _phrase: ClassVar[str] = "Robinhood refused"


class UnexpectedResponseError(RequestFailedError):
    """Robinhood answered with a success status and a body the call can't use.

    Raised for a body that isn't JSON where JSON is expected, a page without a ``results``
    list, and a page whose ``next`` link leads off Robinhood's HTTPS hosts; ``status`` and
    ``body`` hold that answer. Raised also, with no status or body, for an answer whose
    content encoding can't be decoded.
    """

    _phrase: ClassVar[str] = "Unexpected answer"


class RequestTimeoutError(RequestFailedError):
    """The request timed out: connecting, sending, waiting for the answer or for a connection.

    There is no answer, so ``status`` and ``body`` are ``None``; the message ends with the
    httpx2 timeout's class name.
    """

    _phrase: ClassVar[str] = "Timed out"


class ConnectionFailedError(RequestFailedError):
    """The request got no answer for another reason: no connection, a broken one, or a loop.

    Raised for a refused connection, a host name that doesn't resolve, a protocol error,
    and too many redirects. ``status`` and ``body`` are ``None``; the message ends with the
    httpx2 error's class name.
    """

    _phrase: ClassVar[str] = "Connection failed"
