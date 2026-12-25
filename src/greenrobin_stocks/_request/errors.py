"""The exceptions a request to Robinhood raises when it fails, or its answer lacks a field."""

import re
from collections.abc import Sequence
from typing import ClassVar, Final, cast

from greenrobin_stocks._core import REPORT_ANSWER, GreenrobinStocksError
from greenrobin_stocks._request.redaction import ID_PLACEHOLDER, redacted_url

# The most characters of Robinhood's reason a refusal's message quotes; ``body`` holds the rest.
REASON_LIMIT: Final = 120
# What of the reason may be an account number, a token, a key or an email address, each shown
# as ``{id}``, as the URL shows such a path segment: a word holding ``@``, a word mixing letters
# and digits, and digits, alone or in groups joined by ``-`` or a space, six or more in all.
_AT_WORD = re.compile(r"(?<!\S)\S*@\S*")
_MAYBE_SECRET = re.compile(r"\b(?=\w*[^\W\d_])(?=\w*\d)\w+|(?<!\w)(\d+(?:[- ]\d+)*)(?!\w)|\d{6,}")
_SECRET_DIGITS = 6


def robinhood_reason(body: object) -> str | None:
    """Return Robinhood's own reason in a refused request's ``body``, quoted for the message.

    The reason is the ``detail`` text of a JSON object body, else the first ``detail`` of its
    ``errors`` list, the official Crypto Trading API's form. Each run of whitespace, line
    breaks included, becomes one space. These then become ``{id}``: each word holding ``@``,
    each word mixing letters and digits, each run of six digits or more, and each run of digit
    groups joined by ``-`` or a space that holds six digits or more in all, such as
    ``1234-5678-9012``. These stay as written: a word of letters alone, such as a name or a key
    with no digit; a number of five digits or fewer, beside a masked word too (``5QR-12345``
    shows as ``{id}-12345``); and digits split by ``,``, ``.``, ``_`` or ``/`` into groups of
    five digits or fewer, such as ``1,234,567,890``, ``1234.5678.9012`` or ``12_345_678``. A
    reason longer than ``REASON_LIMIT`` characters is then cut there, before any ``{id}`` the
    limit would split, and says so. ``repr`` quotes it, escaping any other control character, so
    the message stays on one line.

    Args:
        body: The refusal's body, as ``RequestFailedError.body`` holds it.

    Returns:
        The quoted reason, or ``None`` when the body holds no such text or only whitespace.

    >>> robinhood_reason({"detail": "Not enough buying power."})
    "'Not enough buying power.'"
    >>> robinhood_reason({"errors": [{"attr": None, "detail": "Account 5QR12345 is closed."}]})
    "'Account {id} is closed.'"
    >>> robinhood_reason({"detail": "Card 1234-5678-9012 for jane@example.com and 12345 shares"})
    "'Card {id} for {id} and 12345 shares'"
    >>> robinhood_reason("<html>Bad Gateway</html>") is None
    True
    """
    text = _reason_text(body)
    if text is None:
        return None
    # Addresses first, so a digit group can't take part of one and leave the rest.
    reason = _MAYBE_SECRET.sub(_masked, _AT_WORD.sub(ID_PLACEHOLDER, " ".join(text.split())))
    if not reason:
        return None
    if len(reason) <= REASON_LIMIT:
        return repr(reason)
    # A placeholder the limit would split is left out whole. Those start from REASON_LIMIT - edge
    # to REASON_LIMIT - 1; ``find`` matches only one lying wholly before REASON_LIMIT + edge, so
    # one starting at the limit, which the cut drops anyway, is not matched.
    edge = len(ID_PLACEHOLDER) - 1
    split = reason.find(ID_PLACEHOLDER, REASON_LIMIT - edge, REASON_LIMIT + edge)
    cut = reason[: REASON_LIMIT if split == -1 else split].rstrip()
    return f"{cut + '…'!r} (cut short; body holds the whole text)"


def _masked(found: re.Match[str]) -> str:
    # Group 1 is _MAYBE_SECRET's only group, the digit-group alternative; the other two always mask.
    groups = found.group(1)
    if groups is not None and sum(map(str.isdigit, groups)) < _SECRET_DIGITS:
        return groups
    return ID_PLACEHOLDER


def _reason_text(body: object) -> str | None:
    if not isinstance(body, dict):
        return None
    record = cast("dict[str, object]", body)
    detail = record.get("detail")
    if isinstance(detail, str):
        return detail
    errors = record.get("errors")
    if not isinstance(errors, list) or not errors:
        return None
    first = cast("list[object]", errors)[0]
    if not isinstance(first, dict):
        return None
    detail = cast("dict[str, object]", first).get("detail")
    return detail if isinstance(detail, str) else None


class RequestFailedError(GreenrobinStocksError):
    """A request to Robinhood failed; catch it to handle every kind of request failure.

    A failed request raises one of its kinds: ``RequestRefusedError``, ``UnexpectedResponseError``,
    ``RequestTimeoutError`` or ``ConnectionFailedError``; a cancel-all with a failed cancel, or with
    an open order it couldn't cancel, raises ``CancelAllError``, except that an official Crypto
    Trading API cancel answered 401 stops ``cancel_all_crypto_api_orders`` with
    ``CryptoApiKeysRefusedError`` instead. The message names the kind, the method, the redacted URL,
    the status when Robinhood answered, and a short reason; a ``RequestRefusedError``'s also
    quotes Robinhood's own reason when its body gives one, cut to its first 120 characters.
    That quote shows as ``{id}`` each word holding ``@`` or mixing letters and digits, and each
    run of six digits or more, counting digit groups joined by ``-`` or a space as one run, such
    as ``1234-5678-9012``. A word of letters alone, such as a name or a key with no digit, a
    number of five digits or fewer, beside a masked word too (``{id}-12345``), and digits split
    by ``,``, ``.``, ``_`` or ``/`` into groups of five digits or fewer, such as
    ``1,234,567,890``, stay as written. The message never holds the rest of the response body, a
    header value or a query value, so it is safe to log; read the body from ``body``.

    A request sent with the client's session and answered 401 is sent again once, after the session
    is renewed. A method whose Raises section gives a note adds it to ``__notes__`` when its POST
    fails after it was sent in a way Robinhood may have acted on, which the error guide's "When
    an order may have been placed" section states by status; a POST never sent gets none. The
    note is printed with the traceback, not in the message. An order placement's, or a bank
    deposit's or withdrawal's, error that carries such a note, or ends its message with what
    Robinhood may have done, also holds the ``ref_id`` that POST was sent with, in the note or
    message and in ``ref_id``.

    Attributes:
        method: The request's method, upper-case, such as ``"GET"``.
        url: The URL the call requested, redacted: no user name, password or query string;
            the fixed endpoint words ``v1``, ``v2``, ``sp500`` and ``oauth2`` shown as they
            are, and every other path segment holding a digit, such as an account number,
            shown as ``{id}``.
        status: The HTTP status Robinhood answered with, or ``None`` without an answer.
        body: The answer's body: the decoded JSON when it is JSON, else its text, ``""``
            when empty, except ``None`` for an empty success reply that can't be read as its
            record; ``None`` without an answer.
        ref_id: The ``ref_id`` an order's or a bank transfer's POST was sent with, on an
            error after which that order may have been placed or that transfer made; the id
            is also in its note or message. ``None`` on every other error.
    """

    _phrase: ClassVar[str] = "request failed"
    # Whether the message quotes Robinhood's reason from ``body`` (``robinhood_reason``).
    _quotes_reason: ClassVar[bool] = False
    # The clause ending the message, after ``detail``, unless ``detail`` already holds it:
    # ``unreadable_detail`` puts it before what Robinhood may have done, so that ends the message.
    _ending: ClassVar[str | None] = None
    ref_id: str | None = None
    # Kept off the public attributes: set by ``mark_unsent``, read by ``unsent``.
    _unsent: bool = False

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
        self.url = redacted_url(url)
        self.status = status
        self.body = body
        message = f"{self._phrase}: {self.method} {self.url}"
        if status is not None:
            message += f", status {status}"
        reason = robinhood_reason(body) if self._quotes_reason else None
        if reason is not None:
            message += f", saying {reason}"
        if detail is not None:
            message += f": {detail}"
        if self._ending is not None and (detail is None or self._ending not in detail):
            message += f"; {self._ending}"
        super().__init__(message)


def mark_unsent(error: RequestFailedError) -> None:
    """Record that the send ``error`` reports never reached Robinhood.

    Args:
        error: The failure of a send whose connection was never made.
    """
    error._unsent = True  # pyright: ignore[reportPrivateUsage] -- the flag's own setter


def unsent(error: RequestFailedError) -> bool:
    """Whether the send ``error`` reports never reached Robinhood, so nothing was sent.

    True only for a failure before the connection to the request itself was made, not to a
    redirect hop. It speaks for the failed send only: an earlier send of the same call, such
    as the first before a 401 resend, may have reached Robinhood.

    Args:
        error: A failure the request path raised.

    Returns:
        Whether nothing of that send reached Robinhood.
    """
    return error._unsent  # pyright: ignore[reportPrivateUsage] -- the flag's own getter


class RequestRefusedError(RequestFailedError):
    """Robinhood answered with a status outside 200 to 299, such as a rejected order.

    A redirect the library doesn't follow raises it too: one without a ``Location``; one whose
    hop would carry a POST, PATCH or DELETE, with its body, to a URL off Robinhood's HTTPS
    hosts (``Client`` says which redirects keep the method); and any redirect answering an
    official Crypto Trading API request, which follows none. ``status`` and ``body`` hold
    Robinhood's answer: for a rejection, its reason, which the message quotes when the body
    gives it as a ``detail`` text, cut to its first 120 characters (``RequestFailedError`` says
    what it masks). Not every status is a rejection: the error guide's "When an order may have
    been placed" section says after which ones an order may have been placed.
    """

    _phrase: ClassVar[str] = "Robinhood refused"
    _quotes_reason: ClassVar[bool] = True


class UnexpectedResponseError(RequestFailedError):
    """Robinhood answered with a success status and a body the call can't use.

    Raised for a body that isn't JSON where JSON is expected; an empty body to a GET; a page
    without a ``results`` list; a page whose ``next`` link leads off Robinhood's HTTPS hosts
    or back to a page already read; a page of an official Crypto Trading API read whose
    ``next`` link leaves that API's host or path, or holds a dot segment or a user name; a
    page whose ``next`` cursor isn't a non-empty string or asks again for a page already read;
    a POST's success reply that can't be read as the record the call returns (an order, a bank
    transfer or bank account, a transfer between accounts, or a watchlist), which Robinhood may
    have acted on; and an answer whose content encoding can't be decoded.

    From ``transfer_funds_between_accounts``, the ``url`` names the request the answer came
    from; that method's docstring and the error guide say which of them mean the transfer's
    create request wasn't sent.

    ``status`` and ``body`` hold the answer, or are both ``None`` for a content encoding that
    can't be decoded. When the call finds the answer isn't the shape it reads, such as a
    batched answer whose results don't match the values sent, ``status`` is ``None`` and
    ``body`` holds the answer or the records read from it.

    The message says Robinhood may have changed its API and where to report it: at its end, or
    before what Robinhood may have done when the message ends with that.
    """

    _phrase: ClassVar[str] = "unexpected answer"
    _ending: ClassVar[str | None] = REPORT_ANSWER


class IncompleteResponseError(GreenrobinStocksError):
    """A record in Robinhood's answer lacks a field the call needs.

    Raised for a missing field, such as a name, symbol, id, instrument or price, in an answer
    that otherwise has the shape the call reads. A call may also count a value it can't use,
    such as a zero or negative price, as missing; its docstring says which. It isn't a
    ``RequestFailedError``: the request succeeded, and the exception has no method, URL,
    status or body. The message names the field and what was asked about, never a value from
    the answer, and ends by saying Robinhood may have changed its API and where to report it.

    Example:
        >>> from greenrobin_stocks import IncompleteResponseError
        >>> try:
        ...     rh.get_name_by_symbol("AAPL")
        ... except IncompleteResponseError as error:
        ...     print((error.field, error.subject))
        ...     print(error)
        ('name', 'AAPL')
        Robinhood's answer for 'AAPL' has no name; Robinhood may have changed its API: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues

    Attributes:
        field: The missing field, such as ``"name"`` or ``"id"``.
        subject: The symbol, URL or market asked about, or ``None`` when there is none.
    """

    def __init__(self, field: str, *, subject: str | None = None) -> None:
        """Build the exception for the missing ``field``.

        Args:
            field: The missing field or link name.
            subject: The symbol, URL or market asked about, if one.
        """
        self.field = field
        self.subject = subject
        about = "" if subject is None else f" for {subject!r}"
        super().__init__(f"Robinhood's answer{about} has no {field}; {REPORT_ANSWER}")


class RequestTimeoutError(RequestFailedError):
    """The request timed out: connecting, sending, waiting for the answer or for a connection.

    There is no answer, so ``status`` and ``body`` are ``None``; the message ends by saying
    which wait ran out, such as ``no answer came within the timeout``.
    """

    _phrase: ClassVar[str] = "timed out"


class ConnectionFailedError(RequestFailedError):
    """The request got no answer for another reason: no connection, a broken one, or a loop.

    Raised for a refused connection, a host name that doesn't resolve, a protocol error,
    too many redirects, and a request or stream opening after the client's ``close()``,
    which sends nothing. ``status`` and ``body`` are ``None``; the message ends by saying what
    failed, such as ``the connection couldn't be made``, or that the client was closed.
    """

    _phrase: ClassVar[str] = "connection failed"


class RetryLaterError(RequestRefusedError):
    """Robinhood answered 429 or 503 (too many requests, or unavailable) and asks to wait.

    Raised for a GET when the client's retries or the total wait are used up, or
    ``Retry-After`` asks for longer than the wait left; the client's ``max_retries`` entry
    gives the limits. A POST, PATCH or DELETE answered 429 or 503 raises it at once and is never sent
    again. ``status`` and ``body`` hold the last answer; the message ends with the wait.

    A session renewal held off after such an answer, as the authentication guide describes,
    raises it without sending the token POST, with ``status`` and ``body`` ``None``.

    Attributes:
        retry_after: The seconds the last answer's ``Retry-After`` asked for, read from
            its seconds or its HTTP date; ``None`` when it had none or none readable. For a
            renewal held off, the seconds left of the wait.
    """

    _phrase: ClassVar[str] = "retry later"

    def __init__(  # noqa: PLR0913 -- the request failure's keywords, plus the wait
        self,
        *,
        method: str,
        url: str,
        status: int | None = None,
        body: object | None = None,
        detail: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        """Build the exception and its message, which ends with the wait asked for.

        Args:
            method: The request's method, in any case.
            url: The URL the call requested, redacted here if it isn't already.
            status: The HTTP status of the answer, if there was one.
            body: The answer's body, if there was one.
            detail: A short fixed reason, put before the wait.
            retry_after: The seconds ``Retry-After`` asked for, if it was readable.
        """
        self.retry_after = retry_after
        wait = (
            "Robinhood didn't say how long to wait"
            if retry_after is None
            else f"retry after {retry_after:g} s"
        )
        super().__init__(
            method=method,
            url=url,
            status=status,
            body=body,
            detail=wait if detail is None else f"{detail}, {wait}",
        )


class CancelAllError(RequestFailedError):
    """A cancel-all cancelled what it could, and a cancel failed or an open order was left.

    Each cancel was tried, whether or not an earlier one failed. An open order whose id or
    record can't be read isn't cancelled but counted in ``uncancelled``, and the others are
    still cancelled: cancel it in the Robinhood app. A cancel that timed out, lost its
    connection or got a 5xx or an answer the call can't read after it was sent may still have
    gone through: call the cancel-all again with the same ``account_number`` to cancel the
    rest, or read ``get_all_stock_orders`` or ``get_all_option_orders`` with the same
    ``account_number`` for the orders that still have a cancel URL (``cancel`` on a stock order,
    ``cancel_url`` on an option order); that read's Raises say when it fails. For a crypto
    cancel-all, read the open orders, which cover the whole history. For
    ``cancel_all_crypto_api_orders``, an order counted as cancelled may still read open for a
    few seconds after its cancel is taken: read the open orders again with
    ``get_all_open_crypto_api_orders`` after a moment to see what is left.

    When a cancel failed, the exception the first failed cancel raised is the ``__cause__``,
    and ``method``, ``url``, ``status`` and ``body`` are its: the cancel's own, or the session
    refresh's when a renewal before the cancel or after its 401 failed without ending the
    session, such as a refresh answered 429 or 503. When no cancel failed, they are the
    open-order read's, with no status, and ``body`` holds the records of the open orders not
    cancelled. The message gives how many cancels failed and the kind of the first
    failure, and how many open orders weren't cancelled, never an order id.

    Attributes:
        cancelled_ids: The ids of the orders whose cancel Robinhood accepted, in the order
            sent.
        failed_ids: The ids of the orders whose cancel raised a ``RequestFailedError``, in
            the order sent.
        uncancelled: How many open orders weren't cancelled because their id or record
            can't be read; ``0`` when every open order was tried.
    """

    _phrase: ClassVar[str] = "cancel-all failed"

    def __init__(
        self,
        *,
        cancelled_ids: Sequence[str],
        failed_ids: Sequence[str],
        first_failure: RequestFailedError,
        uncancelled: int = 0,
    ) -> None:
        """Build the exception from the cancels' outcomes, chained to the first failure.

        Args:
            cancelled_ids: The ids whose cancel succeeded, in the order sent.
            failed_ids: The ids whose cancel failed, in the order sent.
            first_failure: The exception the first failed cancel raised, a failed session
                refresh's included, or, when none failed, one for the open-order read; it
                becomes ``__cause__``, and its method, URL, status and body become this one's.
            uncancelled: How many open orders weren't cancelled because their id or record
                can't be read.
        """
        self.cancelled_ids = tuple(cancelled_ids)
        self.failed_ids = tuple(failed_ids)
        self.uncancelled = uncancelled
        parts: list[str] = []
        if self.failed_ids:
            total = len(self.cancelled_ids) + len(self.failed_ids)
            parts.append(
                f"{len(self.failed_ids)} of {total} cancels failed, "
                f"the first with {type(first_failure).__name__}"
            )
        if uncancelled:
            parts.append(uncancelled_text(uncancelled))
        super().__init__(
            method=first_failure.method,
            url=first_failure.url,
            status=first_failure.status,
            body=first_failure.body,
            detail="; ".join(parts) or None,
        )
        self.__cause__ = first_failure


def uncancelled_text(uncancelled: int) -> str:
    """Return how many open orders a cancel-all couldn't cancel, and where to cancel them.

    Args:
        uncancelled: How many open orders weren't cancelled because their id or record
            can't be read; at least 1.

    Returns:
        The count and the pointer to the Robinhood app, naming no order id.
    """
    if uncancelled == 1:
        return (
            "1 open order with an id or record that can't be read wasn't cancelled: "
            "cancel it in the Robinhood app"
        )
    return (
        f"{uncancelled} open orders with an id or record that can't be read weren't "
        "cancelled: cancel them in the Robinhood app"
    )
